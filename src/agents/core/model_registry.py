# src/agents/core/model_registry.py
"""模型注册表与档案定义。"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, List, Optional


class ModelType(str, Enum):
    TEXT_FORMATTER = "TEXT_FORMATTER"
    STRUCTURED_EXTRACTOR = "STRUCTURED_EXTRACTOR"
    QUERY_ASSISTANT = "QUERY_ASSISTANT"
    SCIENTIFIC_ANALYSIS = "SCIENTIFIC_ANALYSIS"
    INTELLIGENCE_SUMMARIZER = "INTELLIGENCE_SUMMARIZER"
    EMBEDDING_MODEL = "EMBEDDING_MODEL"
    TEST_MODEL = "TEST_MODEL"


class ModelStatus(str, Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"
    RETIRED = "RETIRED"


@dataclass(frozen=True)
class ModelProfile:
    model_id: str
    model_version: str
    display_name: str
    provider: str
    endpoint_ref: str
    model_type: ModelType
    supported_domains: FrozenSet[str]
    supported_task_types: FrozenSet[str]
    supported_input_types: FrozenSet[str]
    output_schema_version: str
    context_limit: int
    data_classifications: FrozenSet[str]
    deployment_scope: str
    risk_level: str
    cost_class: str
    latency_class: str
    quality_status: str
    approval_status: str
    status: ModelStatus = ModelStatus.ACTIVE


_RISK_ORDER = {"R0": 0, "R1": 1, "R2": 2, "R3": 3}


class ModelRegistry:
    def __init__(self):
        self._models: Dict[str, ModelProfile] = {}

    def register(self, profile: ModelProfile):
        self._models[f"{profile.model_id}@{profile.model_version}"] = profile

    def get_eligible_models(
        self, task_type: str, domain: str, risk_level: str
    ) -> List[ModelProfile]:
        """根据任务类型、领域和风险级别筛选可用模型。

        风险约束：模型 risk_level <= 任务 risk_level。
        （R1 任务不能选 R2/R3 模型，避免低风险任务误用高成本/高风险模型。）
        """
        task_risk_ord = _RISK_ORDER.get(risk_level, 99)
        eligible: List[ModelProfile] = []
        for m in self._models.values():
            if m.status != ModelStatus.ACTIVE:
                continue
            if task_type not in m.supported_task_types and "*" not in m.supported_task_types:
                continue
            if domain not in m.supported_domains and "*" not in m.supported_domains:
                continue
            model_risk_ord = _RISK_ORDER.get(m.risk_level, 99)
            if model_risk_ord > task_risk_ord:
                continue
            eligible.append(m)
        return eligible


# 全局单例
_default_registry = ModelRegistry()


def get_model_registry() -> ModelRegistry:
    return _default_registry


def _init_default_models():
    test_model = ModelProfile(
        model_id="TEST-ELIGIBILITY-ECHO",
        model_version="1.0.0",
        display_name="确定性测试模型（Echo）",
        provider="internal",
        endpoint_ref="local://test_model",
        model_type=ModelType.TEST_MODEL,
        supported_domains=frozenset({"scientific", "intelligence"}),
        supported_task_types=frozenset({"*"}),
        supported_input_types=frozenset({"json"}),
        output_schema_version="1.0",
        context_limit=4096,
        data_classifications=frozenset({"public", "internal"}),
        deployment_scope="local",
        risk_level="R1",
        cost_class="low",
        latency_class="fast",
        quality_status="test_only",
        approval_status="approved_for_test",
        status=ModelStatus.ACTIVE,
    )
    _default_registry.register(test_model)

    test_sci_model = ModelProfile(
        model_id="TEST-SCI-ANALYSIS",
        model_version="1.0.0",
        display_name="科学分析测试模型",
        provider="internal",
        endpoint_ref="local://test_sci_model",
        model_type=ModelType.SCIENTIFIC_ANALYSIS,
        supported_domains=frozenset({"scientific"}),
        supported_task_types=frozenset({"SCI-S2-EVIDENCE-PACKAGE-DRAFT"}),
        supported_input_types=frozenset({"json"}),
        output_schema_version="1.0",
        context_limit=8192,
        data_classifications=frozenset({"public"}),
        deployment_scope="local",
        risk_level="R2",  # 高风险
        cost_class="medium",
        latency_class="fast",
        quality_status="test_only",
        approval_status="approved_for_test",
        status=ModelStatus.ACTIVE,
    )
    _default_registry.register(test_sci_model)


_init_default_models()