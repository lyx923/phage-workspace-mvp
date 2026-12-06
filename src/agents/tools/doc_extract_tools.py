# src/agents/tools/doc_extract_tools.py
"""DOC-EXTRACT 全量抽取工具集。"""
import json
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse

from src.agents.core.errors import AgentError, AgentErrorCode
from src.agents.core.models import SourceReference
from src.agents.tools.base import AgentTool, ToolExecutionContext, ToolResult

try:
    import requests
except ImportError:
    requests = None

try:
    from config import Config
except Exception:
    Config = None


# ============================================================
# 通用辅助
# ============================================================
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

_HEADING_RE = re.compile(r"<(h[1-3])[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")


def _fetch(url: str, timeout: int = 25) -> Optional[str]:
    if requests is None:
        return None
    try:
        r = requests.get(url, headers=_HEADERS, timeout=timeout)
        r.raise_for_status()
        r.encoding = r.apparent_encoding or r.encoding or "utf-8"
        return r.text
    except Exception:
        return None


def _strip_html(text: str) -> str:
    text = _TAG_RE.sub(" ", text or "")
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
    text = text.replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
    return _WS_RE.sub(" ", text).strip()


def _extract_title(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.IGNORECASE | re.DOTALL)
    if not m:
        return ""
    return _strip_html(m.group(1))


def _segments_by_heading(html: str, max_chars: int = 3200) -> List[Dict[str, Any]]:
    """按 h1~h3 切段；无标题时按段落贪心拼。"""
    segments: List[Dict[str, Any]] = []
    heading_positions = []
    for m in _HEADING_RE.finditer(html or ""):
        heading_positions.append({
            "start": m.start(),
            "end": m.end(),
            "level": m.group(1).lower(),
            "heading": _strip_html(m.group(2)),
        })

    if not heading_positions:
        body = _strip_html(html or "")
        buf, idx = "", 0
        for para in re.split(r"(?<=[。！？!?])\s+", body):
            if len(buf) + len(para) > max_chars and buf:
                segments.append({"index": idx, "heading": "", "text": buf.strip()})
                idx += 1
                buf = para
            else:
                buf += (" " if buf else "") + para
        if buf.strip():
            segments.append({"index": idx, "heading": "", "text": buf.strip()})
        return segments

    for i, h in enumerate(heading_positions):
        start = h["end"]
        end = heading_positions[i + 1]["start"] if i + 1 < len(heading_positions) else len(html)
        chunk_html = (html or "")[start:end]
        text = _strip_html(chunk_html)
        if not text and not h["heading"]:
            continue
        if len(text) > max_chars * 2:
            sub_buf, sub_idx = "", 0
            for para in re.split(r"(?<=[。！？!?])\s+", text):
                if len(sub_buf) + len(para) > max_chars and sub_buf:
                    segments.append({
                        "index": len(segments),
                        "heading": h["heading"] if sub_idx == 0 else f"{h['heading']} (续)",
                        "text": sub_buf.strip(),
                    })
                    sub_idx += 1
                    sub_buf = para
                else:
                    sub_buf += (" " if sub_buf else "") + para
            if sub_buf.strip():
                segments.append({
                    "index": len(segments),
                    "heading": h["heading"] if sub_idx == 0 else f"{h['heading']} (续)",
                    "text": sub_buf.strip(),
                })
        else:
            segments.append({
                "index": len(segments),
                "heading": h["heading"],
                "text": text.strip(),
            })
    return segments


def _call_llm(system_prompt: str, user_prompt: str, max_tokens: int = 6000) -> str:
    if Config is None or not getattr(Config, "DS_API_KEY", None):
        return ""
    try:
        from openai import OpenAI
        client = OpenAI(api_key=Config.DS_API_KEY, base_url=Config.DS_BASE_URL)
        create_kwargs = {
            "model": getattr(Config, "DS_MODEL", "deepseek-chat"),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        if getattr(Config, "DS_MODEL_SUPPORTS_THINKING", False):
            create_kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
        resp = client.chat.completions.create(**create_kwargs)
        return (resp.choices[0].message.content or "").strip()
    except Exception:
        return ""


def _safe_json(raw: str, fallback: dict) -> dict:
    if not raw:
        return dict(fallback)
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```\s*$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        return dict(fallback)


def _normalize_name(name: str) -> str:
    if not name:
        return ""
    return re.sub(r"[\s·•\.\,\-_/]+", "", name).lower()


# ============================================================
# 1. DocumentSegmentTool
# ============================================================
class DocumentSegmentTool(AgentTool):
    tool_id = "doc.segment"
    version = "0.1"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]] = None) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        url = payload.get("source_url")
        if not isinstance(url, str) or not url.strip():
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "source_url 不能为空")
        if not url.startswith("http"):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "source_url 必须是 http(s) URL")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        self.validate_input(payload)
        url = payload["source_url"].strip()
        html = _fetch(url)
        if not html:
            return ToolResult(
                status="failed",
                data={"source_url": url, "reason": "fetch_failed"},
                artifact_type="query_result",
                errors=[f"抓取失败: {url}"],
            )
        title = _extract_title(html)
        segments = _segments_by_heading(html)
        report = {
            "scenario_id": "DOC-EXTRACT",
            "source_url": url,
            "title": title,
            "segment_count": len(segments),
            "segments": segments,
            "limitations": [
                "分段按 h1~h3 标题锚点切分，无标题时按段落贪心切分。",
                "每段最长约 3200 字符，超长会在句号处二次切分。",
            ],
        }
        return ToolResult(
            status="completed",
            data=report,
            artifact_type="query_result",
            source_references=[
                SourceReference(
                    source_id=f"DOC:{urlparse(url).netloc}",
                    source_type="webpage",
                    locator=url,
                    trust_status="UNREVIEWED_SOURCE",
                )
            ],
            warnings=[] if segments else ["未解析到有效分段"],
        )


# ============================================================
# 2. EntityExtractTool
# ============================================================
class EntityExtractTool(AgentTool):
    tool_id = "doc.entity_extract"
    version = "0.1"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]] = None) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        prev = payload.get("_prev_artifacts") or []
        if not prev or not isinstance(prev, list):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少 _prev_artifacts（segment 产物）")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        self.validate_input(payload)
        segments_doc = next(
            (a for a in (payload.get("_prev_artifacts") or []) if a.get("scenario_id") == "DOC-EXTRACT"),
            None,
        )
        if not segments_doc:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "未找到 segment 产物")
        segments = segments_doc.get("segments") or []
        joined = "\n\n".join(
            f"[{i+1}] {s.get('heading') or ''}\n{s.get('text') or ''}"
            for i, s in enumerate(segments)
        )[:12000]

        sys_prompt = (
            "你是竞争情报实体抽取助手。只抽取文本中明确出现的实体，"
            "严禁编造。输出严格 JSON，不要 Markdown 代码块。"
        )
        user_prompt = f"""文档正文：

{joined}

请输出 JSON：
{{
  "organizations": [
    {{"canonical_name": "", "organization_type": "biotech/pharma/academic/CRO/tech/other",
      "aliases": [], "description": ""}}
  ],
  "persons": [{{"name": "", "role": "", "organization_name": ""}}],
  "products": [{{"name": "", "product_type": "drug/platform/technology/other", "organization_name": ""}}],
  "pathogens": [{{"species": "", "mentioned_as": ""}}],
  "programs": [
    {{"canonical_name": "", "organization_name": "", "development_stage": "",
      "modality": "", "target_pathogen_species": []}}
  ]
}}
规则：
- 每个实体必须能在正文中找到出处
- 同义词并入 aliases
- 无法确定时填空字符串，不要编造
- 只输出 JSON"""

        raw = _call_llm(sys_prompt, user_prompt, max_tokens=6000)
        parsed = _safe_json(raw, {
            "organizations": [], "persons": [], "products": [],
            "pathogens": [], "programs": [],
        })
        for k in ("organizations", "persons", "products", "pathogens", "programs"):
            parsed.setdefault(k, [])
            if not isinstance(parsed[k], list):
                parsed[k] = []

        report = {
            "scenario_id": "DOC-ENTITY-EXTRACT",
            "source_url": segments_doc.get("source_url"),
            "organizations": parsed["organizations"],
            "persons": parsed["persons"],
            "products": parsed["products"],
            "pathogens": parsed["pathogens"],
            "programs": parsed["programs"],
            "raw_llm_used": bool(raw),
            "limitations": [
                "实体抽取依赖大模型能力。",
                "所有实体未经人工审核，不得直接写入图谱。",
            ],
        }
        return ToolResult(
            status="completed",
            data=report,
            artifact_type="query_result",
            warnings=[] if raw else ["LLM 调用失败，实体列表为空"],
        )


# ============================================================
# 3. EventExtractTool
# ============================================================
class EventExtractTool(AgentTool):
    tool_id = "doc.event_extract"
    version = "0.1"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]] = None) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        prev = payload.get("_prev_artifacts") or []
        if not prev or not isinstance(prev, list):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少 _prev_artifacts（segment 产物）")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        self.validate_input(payload)
        segments_doc = next(
            (a for a in (payload.get("_prev_artifacts") or []) if a.get("scenario_id") == "DOC-EXTRACT"),
            None,
        )
        if not segments_doc:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "未找到 segment 产物")
        segments = segments_doc.get("segments") or []
        joined = "\n\n".join(
            f"[{i+1}] {s.get('heading') or ''}\n{s.get('text') or ''}"
            for i, s in enumerate(segments)
        )[:12000]

        sys_prompt = (
            "你是竞争情报事件抽取助手。只抽取文本中明确描述的事件，"
            "每条事件必须带 evidence_span（原文片段）。严禁编造。输出严格 JSON。"
        )
        user_prompt = f"""文档正文：

{joined}

请输出 JSON：
{{
  "events": [
    {{"event_type": "regulatory_update/funding/acquisition/merger/partnership/clinical_trial_update/publication/patent_event/pipeline_update/other",
      "title": "（不超过 40 字）",
      "factual_summary": "（不超过 150 字）",
      "organization_names": ["涉及的机构名（来自正文）"],
      "program_names": ["涉及的项目名（可选）"],
      "event_date": "YYYY-MM-DD 或空",
      "evidence_span": "事件对应的原文片段（不超过 200 字）"}}
  ]
}}
规则：
- ★ event_type 优先选择：
  - 如果事件属于学术论文发表、实验成果、测序、构建资源库、动物实验等科研产出，选 publication。
  - 如果涉及产品研发阶段、临床前/临床试验，选 pipeline_update。
  - 只有在绝对无法归类时才选 other。
- ★ 日期规则：
  - 必须尽力从正文中寻找任何与时间相关的线索。
  - 只有年份 → YYYY-01-01；只有年月 → YYYY-MM-01；如果是“最近”、“日前”，请根据当前年份输出 YYYY-01-01。
  - 如果正文中确实完全没有提及时间，请输出空字符串 ""。
- evidence_span 必须来自正文，不要编造
- 同一事件在文中多段出现时只输出一条
- ★ 输出规模：events ≤ 20
- 只输出 JSON"""

        raw = _call_llm(sys_prompt, user_prompt, max_tokens=6000)
        parsed = _safe_json(raw, {"events": []})
        events = parsed.get("events") if isinstance(parsed.get("events"), list) else []

        clean_events = []
        for ev in events:
            if not isinstance(ev, dict):
                continue
            title = str(ev.get("title") or "").strip()
            if not title:
                continue
            
            # 日期兜底：如果为空，尝试填当前年份的1月1日，避免时间线断裂
            edate = str(ev.get("event_date") or "").strip()[:10]
            if not edate:
                edate = f"{datetime.now().year}-01-01"

            clean_events.append({
                "event_type": ev.get("event_type") or "other",
                "title": title[:80],
                "factual_summary": str(ev.get("factual_summary") or "")[:300],
                "organization_names": [
                    str(x).strip() for x in (ev.get("organization_names") or []) if str(x).strip()
                ],
                "program_names": [
                    str(x).strip() for x in (ev.get("program_names") or []) if str(x).strip()
                ],
                "event_date": edate,
                "evidence_span": str(ev.get("evidence_span") or "").strip()[:300],
            })

        report = {
            "scenario_id": "DOC-EVENT-EXTRACT",
            "source_url": segments_doc.get("source_url"),
            "events": clean_events,
            "event_count": len(clean_events),
            "raw_llm_used": bool(raw),
            "limitations": [
                "事件抽取依赖大模型能力。",
                "evidence_span 用于人工溯源，不代表已核实。",
                "所有事件未经人工审核，不得直接写入图谱。",
            ],
        }
        return ToolResult(
            status="completed",
            data=report,
            artifact_type="query_result",
            warnings=[] if raw else ["LLM 调用失败，事件列表为空"],
        )


# ============================================================
# 4. EntityMergeTool（确定性）
# ============================================================
class EntityMergeTool(AgentTool):
    tool_id = "doc.merge"
    version = "0.1"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]] = None) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        prev = payload.get("_prev_artifacts") or []
        if not prev:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少 _prev_artifacts")

    def _find_org(self, name: str) -> Optional[str]:
        if not self.query_runner or not name:
            return None
        try:
            rows = self.query_runner(
                """
                MATCH (o:Organization)
                WHERE toLower(o.canonical_name) = toLower($name)
                   OR ANY(alias IN o.aliases WHERE toLower(alias) = toLower($name))
                RETURN o.organization_id AS oid LIMIT 1
                """,
                name=name.strip(),
            )
            return rows[0]["oid"] if rows else None
        except Exception:
            return None

    def _find_program(self, name: str) -> Optional[str]:
        if not self.query_runner or not name:
            return None
        try:
            rows = self.query_runner(
                """
                MATCH (d:DevelopmentProgram)
                WHERE toLower(d.canonical_name) = toLower($name)
                RETURN d.program_id AS pid LIMIT 1
                """,
                name=name.strip(),
            )
            return rows[0]["pid"] if rows else None
        except Exception:
            return None

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        self.validate_input(payload)
        prev = payload.get("_prev_artifacts") or []

        entity_doc = next(
            (a for a in prev if a.get("scenario_id") == "DOC-ENTITY-EXTRACT"), None
        )
        event_doc = next(
            (a for a in prev if a.get("scenario_id") == "DOC-EVENT-EXTRACT"), None
        )
        if entity_doc is None or event_doc is None:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少 entity 或 event 产物")

        merged_orgs: Dict[str, dict] = {}
        for org in entity_doc.get("organizations") or []:
            name = (org.get("canonical_name") or "").strip()
            if not name:
                continue
            key = _normalize_name(name)
            if key not in merged_orgs:
                merged_orgs[key] = {
                    "canonical_name": name,
                    "organization_type": org.get("organization_type") or "other",
                    "aliases": list({*(org.get("aliases") or [])}),
                    "description": (org.get("description") or "").strip(),
                }
            else:
                merged_orgs[key]["aliases"] = list(
                    set(merged_orgs[key]["aliases"]) | set(org.get("aliases") or [])
                )
        merged_progs: Dict[str, dict] = {}
        for prog in entity_doc.get("programs") or []:
            name = (prog.get("canonical_name") or "").strip()
            if not name:
                continue
            key = _normalize_name(name)
            if key not in merged_progs:
                merged_progs[key] = {
                    "canonical_name": name,
                    "organization_name": (prog.get("organization_name") or "").strip(),
                    "development_stage": (prog.get("development_stage") or "").strip(),
                    "modality": (prog.get("modality") or "").strip(),
                    "target_pathogen_species": list(prog.get("target_pathogen_species") or []),
                }

        alignments = {
            "organizations": [],
            "programs": [],
        }
        for org in merged_orgs.values():
            existing = self._find_org(org["canonical_name"])
            alignments["organizations"].append({
                "canonical_name": org["canonical_name"],
                "existing_id": existing,
                "action": "reuse" if existing else "create_candidate",
            })
        for prog in merged_progs.values():
            existing = self._find_program(prog["canonical_name"])
            alignments["programs"].append({
                "canonical_name": prog["canonical_name"],
                "existing_id": existing,
                "action": "reuse" if existing else "create_candidate",
            })

        events = event_doc.get("events") or []
        linked_events = []
        for ev in events:
            ev_orgs = []
            for n in ev.get("organization_names") or []:
                key = _normalize_name(n)
                if key in merged_orgs:
                    ev_orgs.append(merged_orgs[key]["canonical_name"])
            linked_events.append({**ev, "linked_organizations": ev_orgs})

        report = {
            "scenario_id": "DOC-MERGE",
            "source_url": entity_doc.get("source_url") or event_doc.get("source_url"),
            "merged_organizations": list(merged_orgs.values()),
            "merged_programs": list(merged_progs.values()),
            "events": linked_events,
            "alignments": alignments,
            "summary": {
                "organization_count": len(merged_orgs),
                "program_count": len(merged_progs),
                "event_count": len(linked_events),
                "existing_org_matched": sum(1 for a in alignments["organizations"] if a["existing_id"]),
                "existing_program_matched": sum(1 for a in alignments["programs"] if a["existing_id"]),
            },
            "limitations": [
                "实体合并为代码级规范化（去空格/去标点/小写），非语义合并。",
                "图谱对齐仅做 canonical_name / alias 精确匹配，不做模糊匹配。",
                "所有对齐结果均为候选，需人工审核后才能写入正式关系。",
            ],
        }
        return ToolResult(
            status="completed",
            data=report,
            artifact_type="candidate_relation_report",
            warnings=[],
        )


# ============================================================
# 5. DocumentAnalyzeTool
# ============================================================
class DocumentAnalyzeTool(AgentTool):
    tool_id = "doc.analyze"
    version = "0.1"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]] = None) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        prev = payload.get("_prev_artifacts") or []
        if not prev:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少 _prev_artifacts（merge 产物）")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        self.validate_input(payload)
        merge_doc = next(
            (a for a in (payload.get("_prev_artifacts") or []) if a.get("scenario_id") == "DOC-MERGE"),
            None,
        )
        if not merge_doc:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "未找到 merge 产物")

        summary = json.dumps({
            "organizations": merge_doc.get("merged_organizations"),
            "programs": merge_doc.get("merged_programs"),
            "events": merge_doc.get("events"),
            "alignments": merge_doc.get("alignments"),
        }, ensure_ascii=False)[:10000]

        sys_prompt = (
            "你是资深医药竞争情报分析师。基于给定抽取结果撰写深度分析，"
            "语气客观，不得编造未在数据中出现的事实。输出严格 JSON。"
        )
        user_prompt = f"""抽取结果：

{summary}

请输出 JSON：
{{
  "executive_summary": "（不超过 300 字的总体研判）",
  "key_findings": ["关键发现 1", "关键发现 2"],
  "risk_flags": ["风险点 1", "风险点 2"],
  "recommended_actions": ["建议动作 1", "建议动作 2"],
  "data_gaps": ["数据缺口 1", "数据缺口 2"]
}}
规则：
- 只基于上面的抽取结果，不得引入外部知识
- 未在数据中明确出现的事实，不得写入 key_findings
- 建议动作要具体可执行
- 只输出 JSON"""

        raw = _call_llm(sys_prompt, user_prompt, max_tokens=4000)
        parsed = _safe_json(raw, {
            "executive_summary": "（LLM 调用失败，无法生成分析）",
            "key_findings": [], "risk_flags": [],
            "recommended_actions": [], "data_gaps": [],
        })

        report = {
            "scenario_id": "DOC-ANALYZE",
            "source_url": merge_doc.get("source_url"),
            "executive_summary": parsed.get("executive_summary") or "",
            "key_findings": parsed.get("key_findings") or [],
            "risk_flags": parsed.get("risk_flags") or [],
            "recommended_actions": parsed.get("recommended_actions") or [],
            "data_gaps": parsed.get("data_gaps") or [],
            "review_status": "draft",
            "limitations": [
                "本分析由 LLM 基于抽取结果生成，未经人工审核不得作为正式结论。",
                "分析的可靠性取决于实体/事件抽取的准确性。",
                "如需写入正式图谱，请走 RelationChangeRequest 双人确认流程。",
            ],
        }
        return ToolResult(
            status="completed",
            data=report,
            artifact_type="final_report",
            warnings=[] if raw else ["LLM 调用失败，分析字段为空"],
        )


__all__ = [
    "DocumentSegmentTool",
    "EntityExtractTool",
    "EventExtractTool",
    "EntityMergeTool",
    "DocumentAnalyzeTool",
]