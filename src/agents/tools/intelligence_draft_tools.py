# src/agents/tools/intelligence_draft_tools.py
import json
from typing import Callable, List
from src.agents.core.errors import AgentError, AgentErrorCode
from src.agents.tools.base import AgentTool, ToolExecutionContext, ToolResult
from config import Config


class DeepSeekIntelBriefTool(AgentTool):
    tool_id = "intelligence.deepseek_brief"
    version = "1.0.0"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]]) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        if not payload.get("_prev_artifacts"):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少前置步骤的情报数据")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        prev_data = payload.get("_prev_artifacts", [])
        api_key = Config.DS_API_KEY
        
        if not api_key:
            summary_text = "【模拟情报】未配置 API Key，无法生成深度简报。"
        else:
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=Config.DS_BASE_URL)
                
                extracted_info = []
                for item in prev_data:
                    if isinstance(item, dict) and "facts" in item:
                        extracted_info.extend(item.get("facts", []))
                        extracted_info.extend(item.get("unreviewed_items", []))
                
                data_str = json.dumps(extracted_info, ensure_ascii=False)
                if len(data_str) > 10000:
                    data_str = data_str[:10000] + "...(数据截断)"

                prompt = (
                    "你是一名资深的医药竞争情报分析师。请根据提供的原始情报事件列表，撰写一份结构化的《周期情报简报》。\n"
                    "要求：\n"
                    "1. 必须包含以下模块：【核心趋势总结】、【主要竞争对手动态】、【研发进展与风险提示】。\n"
                    "2. 语气客观，只能基于提供的事实进行推理，绝对不能捏造数据。\n"
                    "3. 如果某些事件缺乏来源（source_ids为空），请在【风险提示】中明确指出“存在未证实的情报线索”。\n\n"
                    f"原始情报数据：\n{data_str}"
                )
                
                response = client.chat.completions.create(
                    model=Config.DS_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.4
                )
                summary_text = response.choices[0].message.content
            except Exception as e:
                summary_text = f"【调用失败】大模型接口异常：{str(e)}"

        report = {
            "scenario_id": "INT-I1-PERIODIC-BRIEF-DRAFT",
            "brief_content": summary_text,
            "metadata": {"source_event_count": len(prev_data)}
        }

        return ToolResult(
            status="completed",
            data=report,
            artifact_type="intelligence_brief_draft",
            warnings=[]
        )


class DeepSeekI2SummaryTool(AgentTool):
    tool_id = "intelligence.deepseek_i2_summary"
    version = "1.0.0"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]]) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        if not payload.get("_prev_artifacts"):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少前置步骤的查库数据")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        prev_data = payload.get("_prev_artifacts", [])
        api_key = Config.DS_API_KEY
        
        if not api_key:
            summary_text = "【模拟 I2 分析】未配置 API Key。"
        else:
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=Config.DS_BASE_URL)
                data_str = json.dumps(prev_data, ensure_ascii=False)
                if len(data_str) > 8000: data_str = data_str[:8000] + "...(截断)"
                prompt = (
                    "你是一名资深医药竞争情报分析师。请根据以下未关联病原体的研发项目列表，生成一份【风险与核对清单】。\n"
                    "要求：1. 指出这些项目的潜在风险（如信息不全可能导致误判）；2. 提供人工核对建议；3. 客观中立。\n"
                    f"原始数据：\n{data_str}"
                )
                response = client.chat.completions.create(
                    model=Config.DS_MODEL, 
                    messages=[{"role": "user", "content": prompt}], 
                    temperature=0.3
                )
                summary_text = response.choices[0].message.content
            except Exception as e:
                summary_text = f"【调用失败】{e}"

        return ToolResult(
            status="completed",
            data={"scenario_id": "INT-I2-AI-SUMMARY", "summary_text": summary_text},
            artifact_type="final_report", warnings=[]
        )


class DeepSeekI3ConflictTool(AgentTool):
    tool_id = "intelligence.deepseek_i3_conflict"
    version = "1.0.0"
    domain = "intelligence"
    risk_level = "R1"
    access_mode = "read"

    def __init__(self, *, query_runner: Callable[..., List[dict]]) -> None:
        self.query_runner = query_runner

    def validate_input(self, payload: dict) -> None:
        if not payload.get("_prev_artifacts"):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "缺少前置步骤的查库数据")

    def execute(self, payload: dict, context: ToolExecutionContext) -> ToolResult:
        prev_data = payload.get("_prev_artifacts", [])
        api_key = Config.DS_API_KEY
        
        if not api_key:
            summary_text = "【模拟 I3 分析】未配置 API Key。"
        else:
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=Config.DS_BASE_URL)
                data_str = json.dumps(prev_data, ensure_ascii=False)
                if len(data_str) > 8000: data_str = data_str[:8000] + "...(截断)"
                prompt = (
                    "你是一名资深医药竞争情报分析师。请根据以下多来源冲突数据，撰写一份【冲突分析报告】。\n"
                    "要求：1. 区分真实冲突和时间差异；2. 指出信息来源的独立性风险；3. 不得主观臆断，必须基于事实。\n"
                    f"原始数据：\n{data_str}"
                )
                response = client.chat.completions.create(
                    model=Config.DS_MODEL, 
                    messages=[{"role": "user", "content": prompt}], 
                    temperature=0.3
                )
                summary_text = response.choices[0].message.content
            except Exception as e:
                summary_text = f"【调用失败】{e}"

        return ToolResult(
            status="completed",
            data={"scenario_id": "INT-I3-AI-SUMMARY", "summary_text": summary_text},
            artifact_type="final_report", warnings=[]
        )