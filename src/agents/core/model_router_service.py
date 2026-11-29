# src/agents/core/model_router_service.py
"""模型路由决策服务。"""
from dataclasses import dataclass
from typing import Optional
from .models import AgentTask
from .model_registry import get_model_registry, ModelProfile
from .errors import AgentError, AgentErrorCode

@dataclass
class RoutingDecision:
    selected_model: Optional[ModelProfile]
    mode: str # AUTO, SEMI_AUTO, MANUAL
    reason: str
    candidates: list

class ModelRouterService:
    def decide_model(self, task: AgentTask) -> RoutingDecision:
        """基于任务特征自动路由。"""
        registry = get_model_registry()
        
        # 1. 获取候选模型
        candidates = registry.get_eligible_models(
            task_type=task.task_type,
            domain=task.domain.value,
            risk_level=task.risk_level.value
        )
        
        if not candidates:
            raise AgentError(
                AgentErrorCode.MODEL_INELIGIBLE,
                f"没有找到适用于 {task.task_type} 的模型",
                correlation_id=task.correlation_id
            )
            
        # 2. 路由策略
        # 为了演示半自动，我们将 TEST-ROUTER 或风险为 R1 及其以上的任务强制走半自动
        # 实际业务中，可以根据风险级别 R0/R1 -> AUTO, R2/R3 -> SEMI_AUTO
        if task.task_type == "TEST-ROUTER" or task.risk_level.value in {"R2", "R3"}:
            return RoutingDecision(
                selected_model=None, # 不直接选定
                mode="SEMI_AUTO",
                reason=f"任务风险为 {task.risk_level.value}，需人工确认模型",
                candidates=[c.model_id for c in candidates]
            )
        else:
            selected = candidates[0]
            return RoutingDecision(
                selected_model=selected,
                mode="AUTO",
                reason=f"任务风险为 {task.risk_level.value}，自动匹配到模型 {selected.model_id}",
                candidates=[c.model_id for c in candidates]
            )