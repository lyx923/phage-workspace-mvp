# src/agents/core/intelligence_i3_service.py
"""INT-I3 多来源冲突分析（两步：查库比对 + 大模型总结）。"""
from uuid import uuid4
from .errors import AgentError, AgentErrorCode
from .models import AgentPlan, AgentStep, Domain, PlanStatus, RiskLevel, StepType, TaskStatus


class IntelligenceI3Service:
    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def create_task(self, *, pathogen_id: str, submitted_by: str, user_role: str):
        if not pathogen_id or not pathogen_id.strip():
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "pathogen_id 不能为空")

        task = self.runtime.task_service.create_task(
            task_type="INT-I3-CONFLICT-ANALYSIS",
            domain=Domain.INTELLIGENCE,
            title=f"冲突分析：{pathogen_id}",
            user_request=f"对比 {pathogen_id} 相关的多来源情报，生成冲突候选报告与深度分析。",
            submitted_by=submitted_by,
            assigned_agent="intelligence-agent",
            risk_level=RiskLevel.R1,
            scope={"pathogen_id": pathogen_id},
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.DRAFT,
            target_status=TaskStatus.UNDERSTANDING, actor_id=submitted_by, reason="开始解析 I3 任务",
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.UNDERSTANDING,
            target_status=TaskStatus.PLANNING, actor_id="intelligence-agent", reason="I3 模板匹配成功",
        )

        plan_id = f"PLAN-{uuid4().hex[:12].upper()}"

        step1 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=1, step_type=StepType.VALIDATE_DATA,
            name="多来源冲突比对",
            description="读取情报事件及来源，比对时间与审核状态差异",
            tool_id="intelligence.conflict_analysis",
            tool_version=self.runtime.i3_conflict_tool.version,
            input_references=["pathogen_id"], expected_output_type="conflict_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )

        step2 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=2, step_type=StepType.SYNTHESIZE_RESULT,
            name="生成冲突分析报告",
            description="大模型基于冲突数据生成深度报告",
            tool_id="intelligence.deepseek_i3_conflict",
            tool_version="1.0.0",
            input_references=["_prev_artifacts"], expected_output_type="final_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )

        plan = AgentPlan(
            plan_id=plan_id, task_id=task.task_id, version=1,
            goal_summary="生成冲突候选报告并进行大模型深度分析，不自动写入正式关系",
            assumptions=[], open_questions=[], required_inputs=["pathogen_id"],
            expected_artifacts=["conflict_report", "final_report"],
            steps=[step1, step2], approval_required=True,
            generated_by="INT-I3-TEMPLATE", status=PlanStatus.VALIDATED,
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
            project_scope=task.scope, permission_scope={"role": user_role, "actions": ["read"]},
            schema_version=self.runtime.schema_version, tool_registry_version=self.runtime.tool_registry.version,
            context_policy_version="0.1", source_items=[],
            allowed_object_types=["Pathogen", "DevelopmentProgram", "IntelligenceEvent", "SourceArtifact"],
            excluded_object_types=["Patient", "ClinicalCase"],
        )
        saved = self.runtime.context_repository.create(snapshot)
        task.context_snapshot_id = saved.context_snapshot_id
        self.runtime.task_repository.save(task)
        self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.APPROVED,
            target_status=TaskStatus.EXECUTING, actor_id=actor_id, reason="计划批准后启动 I3 任务",
        )
        return self.runtime.task_repository.get(task.task_id)