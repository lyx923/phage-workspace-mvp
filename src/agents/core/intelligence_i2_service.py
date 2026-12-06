# src/agents/core/intelligence_i2_service.py
"""INT-I2 未关联项目检查（两步：查库 + 大模型总结）。"""
from uuid import uuid4
from .errors import AgentError, AgentErrorCode
from .models import AgentPlan, AgentStep, Domain, PlanStatus, RiskLevel, StepType, TaskStatus


class IntelligenceI2Service:
    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def create_task(self, *, submitted_by: str, user_role: str):
        task = self.runtime.task_service.create_task(
            task_type="INT-I2-UNLINKED-PROGRAM",
            domain=Domain.INTELLIGENCE,
            title="I2 未关联项目检查",
            user_request="扫描所有未关联靶点病原体的研发项目，生成候选关系报告与核对清单。",
            submitted_by=submitted_by,
            assigned_agent="intelligence-agent",
            risk_level=RiskLevel.R1,
            scope={},
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.DRAFT,
            target_status=TaskStatus.UNDERSTANDING, actor_id=submitted_by, reason="开始解析 I2 任务",
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.UNDERSTANDING,
            target_status=TaskStatus.PLANNING, actor_id="intelligence-agent", reason="I2 模板匹配成功",
        )

        plan_id = f"PLAN-{uuid4().hex[:12].upper()}"

        step1 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=1, step_type=StepType.READ_DATA,
            name="扫描未关联项目",
            description="全图扫描 DevelopmentProgram 节点，找出缺乏 TARGETS_PATHOGEN 关系的项目",
            tool_id="intelligence.unlinked_program_check",
            tool_version=self.runtime.i2_check_tool.version,
            input_references=[], expected_output_type="candidate_relation_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )

        step2 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=2, step_type=StepType.SYNTHESIZE_RESULT,
            name="生成风险与核对清单",
            description="大模型分析未关联项目的潜在风险与核对建议",
            tool_id="intelligence.deepseek_i2_summary",
            tool_version="1.0.0",
            input_references=["_prev_artifacts"], expected_output_type="final_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )

        plan = AgentPlan(
            plan_id=plan_id, task_id=task.task_id, version=1,
            goal_summary="扫描并生成未关联靶点病原体的项目候选关系报告，并给出核对清单",
            assumptions=[], open_questions=[], required_inputs=[],
            expected_artifacts=["candidate_relation_report", "final_report"],
            steps=[step1, step2], approval_required=True,
            generated_by="INT-I2-TEMPLATE", status=PlanStatus.VALIDATED,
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
            schema_version=self.runtime.schema_version, tool_registry_version=self.runtime.tool_registry.version,
            context_policy_version="0.1", source_items=[],
            allowed_object_types=["DevelopmentProgram", "Pathogen"], excluded_object_types=[],
        )
        saved = self.runtime.context_repository.create(snapshot)
        task.context_snapshot_id = saved.context_snapshot_id
        self.runtime.task_repository.save(task)
        self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.APPROVED,
            target_status=TaskStatus.EXECUTING, actor_id=actor_id, reason="计划批准后启动 I2 任务",
        )
        return self.runtime.task_repository.get(task.task_id)