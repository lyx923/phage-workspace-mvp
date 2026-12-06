# src/agents/core/scientific_s3_service.py
from uuid import uuid4
from .errors import AgentError, AgentErrorCode
from .models import AgentPlan, AgentStep, Domain, PlanStatus, RiskLevel, StepType, TaskStatus


class ScientificS3Service:
    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def create_task(self, *, phage_id: str, host_strain_id: str, submitted_by: str, user_role: str):
        task = self.runtime.task_service.create_task(
            task_type="SCI-S3-EVIDENCE-SUMMARY",
            domain=Domain.SCIENTIFIC,
            title=f"智能证据总结：{phage_id} × {host_strain_id}",
            user_request=f"拉取实验数据并生成科学总结",
            submitted_by=submitted_by,
            assigned_agent="scientific-agent",
            risk_level=RiskLevel.R1,
            scope={"phage_id": phage_id, "host_strain_id": host_strain_id},
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.DRAFT,
            target_status=TaskStatus.UNDERSTANDING, actor_id=submitted_by, reason="开始解析 S3",
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.UNDERSTANDING,
            target_status=TaskStatus.PLANNING, actor_id="scientific-agent", reason="S3 模板匹配成功",
        )

        plan_id = f"PLAN-{uuid4().hex[:12].upper()}"

        step1 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}", plan_id=plan_id, sequence=1, step_type=StepType.READ_DATA,
            name="拉取实验数据", description="查询噬菌体与宿主的裂解实验记录",
            tool_id="scientific.draft_evidence_package", tool_version=self.runtime.s2_draft_tool.version,
            input_references=["phage_id", "host_strain_id"], expected_output_type="draft_evidence_package",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )
        step2 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}", plan_id=plan_id, sequence=2, step_type=StepType.SYNTHESIZE_RESULT,
            name="生成科学总结", description="调用大模型基于步骤1的数据生成总结",
            tool_id="scientific.deepseek_summary", tool_version="1.0.0",
            input_references=["_prev_artifacts"], expected_output_type="final_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )

        plan = AgentPlan(
            plan_id=plan_id, task_id=task.task_id, version=1,
            goal_summary="拉取数据并生成大模型总结报告",
            assumptions=[], open_questions=[], required_inputs=["phage_id", "host_strain_id"],
            expected_artifacts=["draft_evidence_package", "final_report"],
            steps=[step1, step2], approval_required=True,
            generated_by="SCI-S3-TEMPLATE", status=PlanStatus.VALIDATED,
        )
        self.runtime.task_service.attach_plan(task.task_id, plan=plan, actor_id="scientific-agent")
        self.runtime.task_service.submit_plan_for_review(task.task_id, actor_id="scientific-agent")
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
            domain=Domain.SCIENTIFIC, user_id=task.submitted_by, agent_id=task.assigned_agent,
            project_scope=task.scope, permission_scope={"role": user_role, "actions": ["read", "create"]},
            schema_version=self.runtime.schema_version, tool_registry_version=self.runtime.tool_registry.version,
            context_policy_version="0.1", source_items=[],
            allowed_object_types=["Phage", "HostStrain", "LysisAssay", "SourceArtifact", "ModelProfile"],
            excluded_object_types=["Patient", "ClinicalCase"],
        )
        saved = self.runtime.context_repository.create(snapshot)
        task.context_snapshot_id = saved.context_snapshot_id
        self.runtime.task_repository.save(task)
        self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.APPROVED,
            target_status=TaskStatus.EXECUTING, actor_id=actor_id, reason="计划批准后启动 S3",
        )
        return self.runtime.task_repository.get(task.task_id)