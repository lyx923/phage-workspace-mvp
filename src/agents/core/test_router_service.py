# src/agents/core/test_router_service.py
"""模型路由测试服务，用于验证路由决策链路。"""
from uuid import uuid4
from .errors import AgentError, AgentErrorCode
from .models import AgentPlan, AgentStep, Domain, PlanStatus, RiskLevel, StepType, TaskStatus


class TestRouterService:
    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def create_task(self, *, submitted_by: str, user_role: str):
        task = self.runtime.task_service.create_task(
            task_type="TEST-ROUTER",
            domain=Domain.INTELLIGENCE,
            title="测试模型路由决策",
            user_request="验证模型注册表和路由服务是否能自动匹配合适的模型。",
            submitted_by=submitted_by,
            assigned_agent="intelligence-agent",
            risk_level=RiskLevel.R1,
            scope={},
        )

        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.DRAFT,
            target_status=TaskStatus.UNDERSTANDING, actor_id=submitted_by,
            reason="开始解析测试路由任务",
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.UNDERSTANDING,
            target_status=TaskStatus.PLANNING, actor_id="intelligence-agent",
            reason="模板匹配成功",
        )

        plan_id = f"PLAN-{uuid4().hex[:12].upper()}"
        step = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=1, step_type=StepType.SYNTHESIZE_RESULT,
            name="调用测试路由模型",
            description="将任务特征发给路由服务，获取决策并调用选中模型",
            tool_id=self.runtime.echo_tool.tool_id,
            tool_version=self.runtime.echo_tool.version,
            input_references=[], expected_output_type="query_result",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )
        plan = AgentPlan(
            plan_id=plan_id, task_id=task.task_id, version=1,
            goal_summary="跑通 ModelRouterService 决策链路",
            assumptions=[], open_questions=[], required_inputs=[],
            expected_artifacts=["query_result"],
            steps=[step], approval_required=True,
            generated_by="SYSTEM", status=PlanStatus.VALIDATED,
        )
        self.runtime.task_service.attach_plan(task.task_id, plan=plan, actor_id="intelligence-agent")
        self.runtime.task_service.submit_plan_for_review(task.task_id, actor_id="intelligence-agent")
        return task, plan

    def activate_approved_task(self, *, task_id: str, actor_id: str, user_role: str):
        task = self.runtime.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status != TaskStatus.APPROVED:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "任务不在 APPROVED 状态",
                correlation_id=task.correlation_id,
            )

        plan = self.runtime.plan_repository.get(task.current_plan_id)
        if plan is None:
            raise AgentError(
                AgentErrorCode.PLAN_NOT_FOUND, "计划不存在",
                correlation_id=task.correlation_id,
            )

        snapshot = self.runtime.context_service.build_snapshot(
            context_snapshot_id=f"CTX-{uuid4().hex[:12].upper()}",
            task_id=task.task_id, plan_id=plan.plan_id, plan_version=plan.version,
            domain=Domain.INTELLIGENCE, user_id=task.submitted_by, agent_id=task.assigned_agent,
            project_scope={}, permission_scope={"role": user_role, "actions": ["read"]},
            schema_version=self.runtime.schema_version,
            tool_registry_version=self.runtime.tool_registry.version,
            context_policy_version="0.1", source_items=[],
            allowed_object_types=["*"], excluded_object_types=[],
        )
        saved = self.runtime.context_repository.create(snapshot)
        task.context_snapshot_id = saved.context_snapshot_id
        self.runtime.task_repository.save(task)
        self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.APPROVED,
            target_status=TaskStatus.EXECUTING, actor_id=actor_id,
            reason="计划批准后启动测试",
        )
        return self.runtime.task_repository.get(task.task_id)