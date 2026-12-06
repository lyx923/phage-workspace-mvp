# src/agents/core/model_input_contract.py
"""模型输入契约。"""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from .models import TrustLevel


@dataclass(frozen=True)
class FieldRule:
    name: str
    type_: str
    required: bool = True
    pattern: Optional[str] = None
    enum_values: FrozenSet[str] = frozenset()
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    min_length: Optional[int] = None
    max_length: Optional[int] = None
    unit: Optional[str] = None
    description: str = ""

    def matches(self, value: Any) -> Tuple[bool, Optional[str]]:
        if value is None or (isinstance(value, str) and not value.strip()):
            if self.required:
                return False, f"必填字段 {self.name} 缺失"
            return True, None

        if self.type_ == "string":
            if not isinstance(value, str):
                return False, f"{self.name} 应为字符串"
            s = value.strip()
            if self.min_length is not None and len(s) < self.min_length:
                return False, f"{self.name} 长度不足 {self.min_length}"
            if self.max_length is not None and len(s) > self.max_length:
                return False, f"{self.name} 长度超过 {self.max_length}"
            if self.pattern and not re.match(self.pattern, s):
                return False, f"{self.name} 不匹配规则 {self.pattern}"
            if self.enum_values and s not in self.enum_values:
                return False, f"{self.name} 不在允许枚举 {sorted(self.enum_values)}"
            return True, None

        if self.type_ in ("int", "float"):
            try:
                n = float(value) if self.type_ == "float" else int(value)
            except (TypeError, ValueError):
                return False, f"{self.name} 不是合法 {self.type_}"
            if self.min_value is not None and n < self.min_value:
                return False, f"{self.name} 小于下限 {self.min_value}"
            if self.max_value is not None and n > self.max_value:
                return False, f"{self.name} 大于上限 {self.max_value}"
            return True, None

        if self.type_ == "date":
            try:
                date.fromisoformat(str(value))
            except ValueError:
                return False, f"{self.name} 不是 YYYY-MM-DD"
            return True, None

        return False, f"未知字段类型 {self.type_}"


@dataclass(frozen=True)
class ModelInputContract:
    scenario_id: str
    tool_id: str
    tool_version: str
    contract_version: str
    description: str
    required_fields: Tuple[FieldRule, ...]
    min_source_count: int = 0
    allowed_trust_levels: FrozenSet[TrustLevel] = frozenset()
    date_range_fields: Tuple[str, str] = field(default_factory=tuple)

    def field_names(self) -> FrozenSet[str]:
        return frozenset(r.name for r in self.required_fields)


_SCI_S1_CONTRACT = ModelInputContract(
    scenario_id="SCI-S1-BATCH-COMPLETENESS",
    tool_id="scientific.batch_completeness",
    tool_version="0.1",
    contract_version="s1-contract-0.1",
    description="实验批次完整性检查的输入契约（R0 只读）",
    required_fields=(
        FieldRule(
            name="experiment_batch_id", type_="string", required=True, min_length=1, max_length=128,
            pattern=r"^(BATCH-|TEST-BATCH-)[A-Za-z0-9_-]+$",
            description="实验批次 ID，形如 BATCH-YYYYMMDD-XXX",
        ),
    ),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)


_SCI_S2_CONTRACT = ModelInputContract(
    scenario_id="SCI-S2-EVIDENCE-PACKAGE-DRAFT",
    tool_id="scientific.draft_evidence_package",
    tool_version="0.1",
    contract_version="s2-contract-0.1",
    description="证据包草稿的输入契约",
    required_fields=(
        FieldRule(name="phage_id", type_="string", required=True, min_length=1, max_length=128, description="噬菌体唯一 ID"),
        FieldRule(name="host_strain_id", type_="string", required=True, min_length=1, max_length=128, description="宿主菌株唯一 ID"),
    ),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)


_INT_I1_CONTRACT = ModelInputContract(
    scenario_id="INT-I1-PERIODIC-BRIEF-DRAFT",
    tool_id="intelligence.periodic_brief",
    tool_version="0.1",
    contract_version="i1-contract-0.1",
    description="周期情报简报的输入契约",
    required_fields=(
        FieldRule(name="pathogen_id", type_="string", required=True, min_length=1, max_length=128, description="病原体 ID"),
        FieldRule(name="date_from", type_="date", required=True, description="起始日期 YYYY-MM-DD"),
        FieldRule(name="date_to", type_="date", required=True, description="结束日期 YYYY-MM-DD"),
    ),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
    date_range_fields=("date_from", "date_to"),
)

_INT_I2_CONTRACT = ModelInputContract(
    scenario_id="INT-I2-UNLINKED-PROGRAM",
    tool_id="intelligence.unlinked_program_check",
    tool_version="0.1",
    contract_version="i2-contract-0.1",
    description="I2 未关联项目检查的输入契约（无需额外输入）",
    required_fields=(),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)

_INT_I3_CONTRACT = ModelInputContract(
    scenario_id="INT-I3-CONFLICT-ANALYSIS",
    tool_id="intelligence.conflict_analysis",
    tool_version="0.1",
    contract_version="i3-contract-0.1",
    description="I3 冲突分析的输入契约",
    required_fields=(
        FieldRule(name="pathogen_id", type_="string", required=True, min_length=1, max_length=128, description="病原体 ID"),
    ),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)

_SCI_S3_COMPARE_CONTRACT = ModelInputContract(
    scenario_id="SCI-S3-EXPERIMENT-COMPARISON",
    tool_id="scientific.biofilm_compare",
    tool_version="1.0.0",
    contract_version="s3-compare-0.1",
    description="生物膜实验对比的输入契约",
    required_fields=(
        FieldRule(name="phage_id", type_="string", required=True, min_length=1, max_length=128, description="噬菌体 ID"),
    ),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)

_INT_I2_SUMMARY_CONTRACT = ModelInputContract(
    scenario_id="INT-I2-AI-SUMMARY",
    tool_id="intelligence.deepseek_i2_summary",
    tool_version="1.0.0",
    contract_version="i2-summary-0.1",
    description="I2 总结契约",
    required_fields=(),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)

_INT_I3_CONFLICT_CONTRACT = ModelInputContract(
    scenario_id="INT-I3-AI-SUMMARY",
    tool_id="intelligence.deepseek_i3_conflict",
    tool_version="1.0.0",
    contract_version="i3-conflict-0.1",
    description="I3 总结契约",
    required_fields=(),
    min_source_count=0,
    allowed_trust_levels=frozenset(),
)


# ★ v0.8.5：DOC-EXTRACT 全量抽取 5 步契约
_DOC_SEGMENT_CONTRACT = ModelInputContract(
    scenario_id="DOC-EXTRACT",
    tool_id="doc.segment",
    tool_version="0.1",
    contract_version="doc-segment-0.1",
    description="文档分段契约",
    required_fields=(
        FieldRule(
            name="source_url",
            type_="string",
            required=True,
            min_length=8,
            max_length=2048,
            description="源文档 URL",
        ),
    ),
)

_DOC_ENTITY_CONTRACT = ModelInputContract(
    scenario_id="DOC-ENTITY-EXTRACT",
    tool_id="doc.entity_extract",
    tool_version="0.1",
    contract_version="doc-entity-0.1",
    description="实体抽取契约（依赖 _prev_artifacts）",
    required_fields=(),
)

_DOC_EVENT_CONTRACT = ModelInputContract(
    scenario_id="DOC-EVENT-EXTRACT",
    tool_id="doc.event_extract",
    tool_version="0.1",
    contract_version="doc-event-0.1",
    description="事件抽取契约（依赖 _prev_artifacts）",
    required_fields=(),
)

_DOC_MERGE_CONTRACT = ModelInputContract(
    scenario_id="DOC-MERGE",
    tool_id="doc.merge",
    tool_version="0.1",
    contract_version="doc-merge-0.1",
    description="合并与对齐契约（依赖 _prev_artifacts）",
    required_fields=(),
)

_DOC_ANALYZE_CONTRACT = ModelInputContract(
    scenario_id="DOC-ANALYZE",
    tool_id="doc.analyze",
    tool_version="0.1",
    contract_version="doc-analyze-0.1",
    description="深度分析契约（依赖 _prev_artifacts）",
    required_fields=(),
)


_CONTRACTS: Dict[Tuple[str, str], ModelInputContract] = {
    (c.tool_id, c.tool_version): c
    for c in (
        _SCI_S1_CONTRACT, _SCI_S2_CONTRACT, _INT_I1_CONTRACT, _INT_I2_CONTRACT,
        _INT_I3_CONTRACT, _SCI_S3_COMPARE_CONTRACT, _INT_I2_SUMMARY_CONTRACT,
        _INT_I3_CONFLICT_CONTRACT,
        # ★ v0.8.5 DOC-EXTRACT 5 步
        _DOC_SEGMENT_CONTRACT, _DOC_ENTITY_CONTRACT, _DOC_EVENT_CONTRACT,
        _DOC_MERGE_CONTRACT, _DOC_ANALYZE_CONTRACT,
    )
}


def get_contract(tool_id: str, tool_version: str) -> Optional[ModelInputContract]:
    return _CONTRACTS.get((tool_id, tool_version))


def list_contracts() -> List[ModelInputContract]:
    return list(_CONTRACTS.values())