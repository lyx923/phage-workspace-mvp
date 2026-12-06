# src/agents/core/doc_extract_service.py
"""DOC-EXTRACT 全量抽取固定模板（5 步）。

流水线：
    1  READ_DATA        doc.segment         抓取 + 分段
    2  SYNTHESIZE       doc.entity_extract  多实体抽取（LLM）
    3  SYNTHESIZE       doc.event_extract   多事件抽取（LLM）
    4  COMPARE_DATA     doc.merge           合并 + 图谱对齐（确定性）
    5  SYNTHESIZE       doc.analyze         深度分析（LLM）
"""
from uuid import uuid4

from .errors import AgentError, AgentErrorCode
from .models import (
    AgentPlan, AgentStep, Domain, PlanStatus, RiskLevel, StepType, TaskStatus,
)


class DocExtractService:
    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def create_task(
        self,
        *,
        source_url: str,
        submitted_by: str,
        user_role: str,
        time_filter: str = "today",
    ):
        url = (source_url or "").strip()
        if not url:
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "source_url 不能为空")
        if not url.startswith("http"):
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "source_url 必须是 http(s) URL")

        # 先检查是否已经抽过
        try:
            with self.runtime.driver.session() as s:
                r = s.run(
                    "MATCH (sa:SourceArtifact) WHERE sa.url = $url RETURN sa.source_id AS id LIMIT 1",
                    url=url,
                ).single()
            already_scraped = bool(r)
        except Exception:
            already_scraped = False

        task = self.runtime.task_service.create_task(
            task_type="DOC-EXTRACT",
            domain=Domain.INTELLIGENCE,
            title=f"文档全量抽取：{url[:60]}",
            user_request=f"对 {url} 做全量实体/事件抽取、图谱对齐与深度分析",
            submitted_by=submitted_by,
            assigned_agent="intelligence-agent",
            risk_level=RiskLevel.R1,
            scope={
                "source_url": url,
                "time_filter": time_filter,
                "already_scraped": already_scraped,
            },
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.DRAFT,
            target_status=TaskStatus.UNDERSTANDING, actor_id=submitted_by,
            reason="开始解析 DOC-EXTRACT 任务",
        )
        task = self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.UNDERSTANDING,
            target_status=TaskStatus.PLANNING, actor_id="intelligence-agent",
            reason="DOC-EXTRACT 模板匹配成功",
        )

        plan_id = f"PLAN-{uuid4().hex[:12].upper()}"

        step1 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=1, step_type=StepType.READ_DATA,
            name="抓取并分段",
            description="抓取源文档 HTML，按标题锚点切分为多个段落",
            tool_id="doc.segment", tool_version="0.1",
            input_references=["source_url"],
            expected_output_type="query_result",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )
        step2 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=2, step_type=StepType.SYNTHESIZE_RESULT,
            name="抽取全量实体",
            description="LLM 逐段抽组织/人物/产品/病原体/项目",
            tool_id="doc.entity_extract", tool_version="0.1",
            input_references=["_prev_artifacts"],
            expected_output_type="query_result",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )
        step3 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=3, step_type=StepType.SYNTHESIZE_RESULT,
            name="抽取全量事件",
            description="LLM 逐段抽事件，每条带 evidence_span 溯源",
            tool_id="doc.event_extract", tool_version="0.1",
            input_references=["_prev_artifacts"],
            expected_output_type="query_result",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )
        step4 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=4, step_type=StepType.COMPARE_DATA,
            name="合并与图谱对齐",
            description="代码级实体合并 + 与图谱已有实体做名称匹配",
            tool_id="doc.merge", tool_version="0.1",
            input_references=["_prev_artifacts"],
            expected_output_type="candidate_relation_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )
        step5 = AgentStep(
            step_id=f"STEP-{uuid4().hex[:12].upper()}",
            plan_id=plan_id, sequence=5, step_type=StepType.SYNTHESIZE_RESULT,
            name="生成深度分析",
            description="LLM 基于合并产物生成风险/决策建议",
            tool_id="doc.analyze", tool_version="0.1",
            input_references=["_prev_artifacts"],
            expected_output_type="final_report",
            risk_level=RiskLevel.R1, approval_required=False, can_retry=True,
        )

        plan = AgentPlan(
            plan_id=plan_id, task_id=task.task_id, version=1,
            goal_summary=(
                "对单篇源文档做全量抽取（多实体 + 多事件），"
                "与图谱做候选对齐，并生成深度分析草稿；"
                "不直接写入正式关系"
            ),
            assumptions=[],
            open_questions=[],
            required_inputs=["source_url"],
            expected_artifacts=["query_result", "candidate_relation_report", "final_report"],
            steps=[step1, step2, step3, step4, step5],
            approval_required=True,
            generated_by="DOC-EXTRACT-TEMPLATE",
            status=PlanStatus.VALIDATED,
        )
        self.runtime.task_service.attach_plan(
            task.task_id, plan=plan, actor_id="intelligence-agent"
        )
        self.runtime.task_service.submit_plan_for_review(
            task.task_id, actor_id="intelligence-agent"
        )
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
            domain=Domain.INTELLIGENCE, user_id=task.submitted_by,
            agent_id=task.assigned_agent, project_scope=task.scope,
            permission_scope={"role": user_role, "actions": ["read"]},
            schema_version=self.runtime.schema_version,
            tool_registry_version=self.runtime.tool_registry.version,
            context_policy_version="0.1", source_items=[],
            allowed_object_types=[
                "Organization", "DevelopmentProgram", "IntelligenceEvent",
                "SourceArtifact", "Pathogen",
            ],
            excluded_object_types=["Patient", "ClinicalCase"],
        )
        saved = self.runtime.context_repository.create(snapshot)
        task.context_snapshot_id = saved.context_snapshot_id
        self.runtime.task_repository.save(task)
        self.runtime.task_service.transition_task(
            task.task_id, expected_status=TaskStatus.APPROVED,
            target_status=TaskStatus.EXECUTING, actor_id=actor_id,
            reason="计划批准后启动 DOC-EXTRACT 任务",
        )
        return self.runtime.task_repository.get(task.task_id)