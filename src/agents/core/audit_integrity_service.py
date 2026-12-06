# src/agents/core/audit_integrity_service.py
"""审计完整性校验（PRD 3.2 验证条件 9）。

在结果审核批准（APPROVED）之前，校验该 artifact 的全链路审计是否完整。
任何一条规则失败 → 抛 AUDIT_INCOMPLETE，禁止 artifact 状态推进到 APPROVED。

校验规则（R1 ~ R7）：
R1  artifact.checksum 与 content 重算结果一致（防篡改）
R2  artifact.context_snapshot_id 非空且可在 repository 中查到
R3  存在 execution_status == SUCCEEDED 的 AgentToolCall，
    其 output_reference == artifact.artifact_id
R4  该 ToolCall 的 context_snapshot_id 与 artifact 一致（同一次执行上下文）
R5  存在 AGENT_ARTIFACT_CREATE 审计事件（object_id == artifact.artifact_id）
R6  存在 AGENT_RESULT_SUBMIT 审计事件（object_id == artifact.artifact_id）
R7  plan 里每个 COMPLETED 的 step，都有 AGENT_STEP_START + AGENT_STEP_COMPLETE

v0.8.5 变更：R5/R6/R7 从"拉全量 timeline 再过滤"改为
"按 (object_type, object_id) 直查"，避免 timeline LIMIT 1000 造成的截断误报。

未注入 tool_call_repository / context_repository 时，R2/R3/R4 只做"存在性"检查，
不查 repository（适配测试环境 / 内存跑）——生产装配必须注入。
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

from .artifact_service import calculate_artifact_checksum
from .errors import AgentError, AgentErrorCode


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class IntegrityViolation:
    rule: str
    object_type: str
    object_id: str
    message: str
    observed: Optional[str] = None
    expected: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "object_type": self.object_type,
            "object_id": self.object_id,
            "message": self.message,
            "observed": self.observed,
            "expected": self.expected,
        }


@dataclass
class IntegrityReport:
    task_id: str
    artifact_id: str
    checked_rules: List[str] = field(default_factory=list)
    violations: List[IntegrityViolation] = field(default_factory=list)
    evaluated_at: str = field(default_factory=_utc_now_iso)

    @property
    def ok(self) -> bool:
        return not self.violations

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "task_id": self.task_id,
            "artifact_id": self.artifact_id,
            "checked_rules": self.checked_rules,
            "violations": [v.to_dict() for v in self.violations],
            "evaluated_at": self.evaluated_at,
        }


class AuditIntegrityService:
    def __init__(
        self,
        *,
        timeline_service,
        tool_call_repository=None,
        context_repository=None,
    ) -> None:
        self.timeline_service = timeline_service
        self.tool_call_repository = tool_call_repository
        self.context_repository = context_repository

    def verify_for_publish(
        self,
        *,
        task,
        plan,
        artifact,
    ) -> IntegrityReport:
        report = IntegrityReport(
            task_id=task.task_id,
            artifact_id=artifact.artifact_id,
        )

        # ── R1: checksum 与 content 一致 ─────────────────
        report.checked_rules.append("R1-checksum-consistent")
        try:
            recomputed = calculate_artifact_checksum(artifact.content)
        except Exception as exc:
            report.violations.append(IntegrityViolation(
                rule="R1-checksum-consistent",
                object_type="AgentArtifact",
                object_id=artifact.artifact_id,
                message=f"无法重算 checksum: {exc}",
            ))
        else:
            if recomputed != artifact.checksum:
                report.violations.append(IntegrityViolation(
                    rule="R1-checksum-consistent",
                    object_type="AgentArtifact",
                    object_id=artifact.artifact_id,
                    message="Artifact checksum 与 content 不一致（疑似篡改）",
                    observed=artifact.checksum,
                    expected=recomputed,
                ))

        # ── R2: context_snapshot_id 非空且可查 ──────────
        report.checked_rules.append("R2-context-snapshot")
        if not artifact.context_snapshot_id:
            report.violations.append(IntegrityViolation(
                rule="R2-context-snapshot",
                object_type="AgentArtifact",
                object_id=artifact.artifact_id,
                message="Artifact 缺失 context_snapshot_id",
            ))
        elif self.context_repository is not None:
            snap = self.context_repository.get(artifact.context_snapshot_id)
            if snap is None:
                report.violations.append(IntegrityViolation(
                    rule="R2-context-snapshot",
                    object_type="ContextSnapshot",
                    object_id=artifact.context_snapshot_id,
                    message="Artifact 引用的 ContextSnapshot 不存在",
                ))

        # ── R3 & R4: ToolCall 全链 ──────────────────────
        report.checked_rules.append("R3-tool-call-succeeded")
        report.checked_rules.append("R4-tool-call-snapshot-match")
        if self.tool_call_repository is not None:
            calls = self.tool_call_repository.list_for_task(task.task_id)
            matching_call = next(
                (
                    c for c in calls
                    if c.output_reference == artifact.artifact_id
                    and c.execution_status.value == "SUCCEEDED"
                ),
                None,
            )
            if matching_call is None:
                report.violations.append(IntegrityViolation(
                    rule="R3-tool-call-succeeded",
                    object_type="AgentToolCall",
                    object_id=artifact.artifact_id,
                    message="未找到指向该 artifact 的 SUCCEEDED AgentToolCall",
                ))
            else:
                if matching_call.context_snapshot_id != artifact.context_snapshot_id:
                    report.violations.append(IntegrityViolation(
                        rule="R4-tool-call-snapshot-match",
                        object_type="AgentToolCall",
                        object_id=matching_call.tool_call_id,
                        message="ToolCall 与 Artifact 的 context_snapshot_id 不一致",
                        observed=matching_call.context_snapshot_id,
                        expected=artifact.context_snapshot_id,
                    ))

        # ── R5: AGENT_ARTIFACT_CREATE（直查 artifact 对象，不走 timeline LIMIT） ──
        report.checked_rules.append("R5-audit-artifact-create")
        try:
            artifact_events = self.timeline_service.get_events_for_object(
                object_type="AgentArtifact",
                object_id=artifact.artifact_id,
                limit=200,
            )
        except Exception as exc:
            report.violations.append(IntegrityViolation(
                rule="R5-audit-artifact-create",
                object_type="AgentTask",
                object_id=task.task_id,
                message=f"无法读取 artifact 审计事件: {exc}",
            ))
            artifact_events = []
        artifact_event_types = {e.get("event_type") for e in artifact_events}
        if "AGENT_ARTIFACT_CREATE" not in artifact_event_types:
            report.violations.append(IntegrityViolation(
                rule="R5-audit-artifact-create",
                object_type="AgentArtifact",
                object_id=artifact.artifact_id,
                message="缺失 AGENT_ARTIFACT_CREATE 审计事件",
            ))

        # ── R6: AGENT_RESULT_SUBMIT ─────────────────────
        report.checked_rules.append("R6-audit-result-submit")
        if "AGENT_RESULT_SUBMIT" not in artifact_event_types:
            report.violations.append(IntegrityViolation(
                rule="R6-audit-result-submit",
                object_type="AgentArtifact",
                object_id=artifact.artifact_id,
                message="缺失 AGENT_RESULT_SUBMIT 审计事件",
            ))

        # ── R7: 每个 COMPLETED step 有 START + COMPLETE（逐个 step 直查） ──
        report.checked_rules.append("R7-audit-step-chain")
        for s in (plan.steps if plan else []):
            if s.status.value != "COMPLETED":
                continue
            try:
                step_events = self.timeline_service.get_events_for_object(
                    object_type="AgentStep",
                    object_id=s.step_id,
                    limit=100,
                )
            except Exception:
                step_events = []
            step_event_types = {e.get("event_type") for e in step_events}
            if "AGENT_STEP_START" not in step_event_types:
                report.violations.append(IntegrityViolation(
                    rule="R7-audit-step-chain",
                    object_type="AgentStep",
                    object_id=s.step_id,
                    message="COMPLETED 步骤缺失 AGENT_STEP_START 审计事件",
                ))
            if "AGENT_STEP_COMPLETE" not in step_event_types:
                report.violations.append(IntegrityViolation(
                    rule="R7-audit-step-chain",
                    object_type="AgentStep",
                    object_id=s.step_id,
                    message="COMPLETED 步骤缺失 AGENT_STEP_COMPLETE 审计事件",
                ))

        return report

    def require_for_publish(
        self,
        *,
        task,
        plan,
        artifact,
        correlation_id: Optional[str] = None,
    ) -> IntegrityReport:
        report = self.verify_for_publish(task=task, plan=plan, artifact=artifact)
        if not report.ok:
            raise AgentError(
                AgentErrorCode.AUDIT_INCOMPLETE,
                "审计完整性校验未通过，禁止发布结果",
                correlation_id=correlation_id,
                details=report.to_dict(),
            )
        return report