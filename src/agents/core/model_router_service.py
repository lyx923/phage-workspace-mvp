# src/agents/core/model_router_service.py
"""模型路由决策服务。"""
from dataclasses import dataclass
from typing import Optional

from .errors import AgentError, AgentErrorCode
from .model_registry import ModelProfile, get_model_registry
from .models import AgentTask


@dataclass
class RoutingDecision:
    selected_model: Optional[ModelProfile]
    mode: str  # AUTO, SEMI_AUTO, MANUAL
    reason: str
    candidates: list  # ["model_id@model_version", ...]


class ModelRouterService:
    def decide_model(self, task: AgentTask) -> RoutingDecision:
        """基于任务特征自动路由。"""
        registry = get_model_registry()

        candidates = registry.get_eligible_models(
            task_type=task.task_type,
            domain=task.domain.value,
            risk_level=task.risk_level.value,
        )

        if not candidates:
            raise AgentError(
                AgentErrorCode.MODEL_INELIGIBLE,
                f"没有找到适用于 {task.task_type} 的模型",
                correlation_id=task.correlation_id,
            )

        # 半自动策略：TEST-ROUTER 或 R2/R3 任务强制人工确认
        if task.task_type == "TEST-ROUTER" or task.risk_level.value in {"R2", "R3"}:
            return RoutingDecision(
                selected_model=None,
                mode="SEMI_AUTO",
                reason=f"任务风险为 {task.risk_level.value}，需人工确认模型",
                candidates=[f"{c.model_id}@{c.model_version}" for c in candidates],
            )
        selected = candidates[0]
        return RoutingDecision(
            selected_model=selected,
            mode="AUTO",
            reason=f"任务风险为 {task.risk_level.value}，自动匹配到模型 {selected.model_id}",
            candidates=[f"{c.model_id}@{c.model_version}" for c in candidates],
        )