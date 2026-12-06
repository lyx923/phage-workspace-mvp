# src/agents/core/intervention_service.py
"""Agent 人工干预服务。

v0.8.4 (Step 5) 变更：
- 新增 takeover：人工接管，Agent 让出执行权（EXECUTING/WAITING_*/→PAUSED）
- 新增 provide_input：WAITING_INPUT → EXECUTING，
  payload 写入 task.scope["human_input_history"] 后迁移状态

v0.8.6 变更：
- provide_input 增加输入历史上限（保留最近 100 条）与 last_input_at 时间戳
"""
from typing import Callable, Optional
from uuid import uuid4

from .errors import AgentError, AgentErrorCode
from .models import (
    AgentIntervention,
    InterventionType,
    TaskStatus,
    utc_now_iso,
)
from .repositories import (
    AgentInterventionRepository,
    AgentTaskRepository,
)


_HUMAN_INPUT_HISTORY_LIMIT = 100


class AgentInterventionService:
    def __init__(
        self,
        *,
        task_repository: AgentTaskRepository,
        intervention_repository: AgentInterventionRepository,
        task_service,
        audit_writer: Callable[..., str],
        id_factory: Optional[Callable[[], str]] = None,
    ) -> None:
        self.task_repository = task_repository
        self.intervention_repository = intervention_repository
        self.task_service = task_service
        self.audit_writer = audit_writer
        self.id_factory = id_factory or (
            lambda: f"INTV-{uuid4().hex[:12].upper()}"
        )

    def _record(
        self,
        *,
        task_id: str,
        intervention_type: InterventionType,
        requested_by: str,
        instruction: str,
        before_state: TaskStatus,
        after_state: TaskStatus,
        affected_step_id: Optional[str] = None,
    ) -> AgentIntervention:
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        return self.intervention_repository.create(
            AgentIntervention(
                intervention_id=self.id_factory(),
                task_id=task_id,
                intervention_type=intervention_type,
                requested_by=requested_by,
                instruction=instruction,
                affected_step_id=affected_step_id,
                before_state=before_state.value,
                after_state=after_state.value,
                correlation_id=task.correlation_id,
            )
        )

    def pause(self, task_id: str, *, requested_by: str, reason: str):
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status not in {
            TaskStatus.EXECUTING,
            TaskStatus.WAITING_INPUT,
            TaskStatus.WAITING_APPROVAL,
        }:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "当前任务状态不能暂停",
                correlation_id=task.correlation_id,
            )
        updated = self.task_service.transition_task(
            task_id,
            expected_status=task.status,
            target_status=TaskStatus.PAUSED,
            actor_id=requested_by,
            reason=reason,
        )
        self._record(
            task_id=task_id,
            intervention_type=InterventionType.PAUSE,
            requested_by=requested_by,
            instruction=reason,
            before_state=task.status,
            after_state=TaskStatus.PAUSED,
        )
        return updated

    def resume(self, task_id: str, *, requested_by: str, reason: str):
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status != TaskStatus.PAUSED:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "只有 PAUSED 任务可以恢复",
                correlation_id=task.correlation_id,
            )
        updated = self.task_service.transition_task(
            task_id,
            expected_status=TaskStatus.PAUSED,
            target_status=TaskStatus.EXECUTING,
            actor_id=requested_by,
            reason=reason,
        )
        self._record(
            task_id=task_id,
            intervention_type=InterventionType.RESUME,
            requested_by=requested_by,
            instruction=reason,
            before_state=TaskStatus.PAUSED,
            after_state=TaskStatus.EXECUTING,
        )
        return updated

    def cancel(self, task_id: str, *, requested_by: str, reason: str):
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status in {
            TaskStatus.CANCELLED,
            TaskStatus.COMPLETED,
            TaskStatus.REJECTED,
        }:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "终态任务不能再次取消",
                correlation_id=task.correlation_id,
            )
        updated = self.task_service.transition_task(
            task_id,
            expected_status=task.status,
            target_status=TaskStatus.CANCELLED,
            actor_id=requested_by,
            reason=reason,
        )
        self._record(
            task_id=task_id,
            intervention_type=InterventionType.CANCEL,
            requested_by=requested_by,
            instruction=reason,
            before_state=task.status,
            after_state=TaskStatus.CANCELLED,
        )
        return updated

    def request_replan(self, task_id: str, *, requested_by: str, comment: str):
        if not comment.strip():
            raise AgentError(
                AgentErrorCode.PLAN_REVIEW_COMMENT_REQUIRED,
                "退回重规划必须填写原因",
            )
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status not in {
            TaskStatus.PLAN_REVIEW,
            TaskStatus.NEEDS_REVISION,
            TaskStatus.FAILED,
        }:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "当前状态不允许请求重规划",
                correlation_id=task.correlation_id,
            )
        target = TaskStatus.NEEDS_REVISION
        if task.status != target:
            updated = self.task_service.transition_task(
                task_id,
                expected_status=task.status,
                target_status=target,
                actor_id=requested_by,
                reason=comment,
            )
        else:
            updated = task
        self._record(
            task_id=task_id,
            intervention_type=InterventionType.REQUEST_REPLAN,
            requested_by=requested_by,
            instruction=comment,
            before_state=task.status,
            after_state=target,
        )
        return updated

    def takeover(self, task_id: str, *, requested_by: str, reason: str):
        """人工接管：Agent 让出执行权，任务转 PAUSED。"""
        if not reason or not reason.strip():
            raise AgentError(
                AgentErrorCode.PLAN_REVIEW_COMMENT_REQUIRED,
                "人工接管必须填写原因",
            )
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status not in {
            TaskStatus.EXECUTING,
            TaskStatus.WAITING_INPUT,
            TaskStatus.WAITING_APPROVAL,
        }:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "当前任务状态不能人工接管",
                correlation_id=task.correlation_id,
            )
        updated = self.task_service.transition_task(
            task_id,
            expected_status=task.status,
            target_status=TaskStatus.PAUSED,
            actor_id=requested_by,
            reason=f"[人工接管] {reason.strip()}",
        )
        self._record(
            task_id=task_id,
            intervention_type=InterventionType.TAKE_OVER,
            requested_by=requested_by,
            instruction=reason.strip(),
            before_state=task.status,
            after_state=TaskStatus.PAUSED,
        )
        return updated

    def provide_input(
        self,
        task_id: str,
        *,
        requested_by: str,
        input_payload: dict,
        reason: str,
    ):
        """人工补充输入：WAITING_INPUT → EXECUTING。

        输入写入 task.scope：
        - ["last_human_input"]   最近一次输入
        - ["last_input_at"]      最近一次输入时间
        - ["human_input_history"] 完整历史（append，最多保留 100 条）
        """
        if not reason or not reason.strip():
            raise AgentError(
                AgentErrorCode.PLAN_REVIEW_COMMENT_REQUIRED,
                "补充输入必须填写原因",
            )
        if not isinstance(input_payload, dict) or not input_payload:
            raise AgentError(
                AgentErrorCode.TOOL_INPUT_INVALID,
                "补充输入必须为非空 JSON 对象",
            )
        task = self.task_repository.get(task_id)
        if task is None:
            raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "任务不存在")
        if task.status != TaskStatus.WAITING_INPUT:
            raise AgentError(
                AgentErrorCode.INVALID_STATE_TRANSITION,
                "只有 WAITING_INPUT 任务可以补充输入",
                correlation_id=task.correlation_id,
            )

        now_iso = utc_now_iso()

        # 先写 scope，再 transition：即便 transition 失败，输入已有记录
        new_scope = dict(task.scope or {})
        history = list(new_scope.get("human_input_history") or [])
        history.append({
            "input": input_payload,
            "provided_by": requested_by,
            "provided_at": now_iso,
            "reason": reason.strip(),
        })
        # ★ v0.8.6：裁剪超长历史，避免 scope 无限膨胀
        if len(history) > _HUMAN_INPUT_HISTORY_LIMIT:
            history = history[-_HUMAN_INPUT_HISTORY_LIMIT:]
        new_scope["human_input_history"] = history
        new_scope["last_human_input"] = input_payload
        new_scope["last_input_at"] = now_iso
        task.scope = new_scope
        self.task_repository.save(task)

        updated = self.task_service.transition_task(
            task_id,
            expected_status=TaskStatus.WAITING_INPUT,
            target_status=TaskStatus.EXECUTING,
            actor_id=requested_by,
            reason=f"[人工补充输入] {reason.strip()}",
        )
        self._record(
            task_id=task_id,
            intervention_type=InterventionType.PROVIDE_INPUT,
            requested_by=requested_by,
            instruction=reason.strip(),
            before_state=TaskStatus.WAITING_INPUT,
            after_state=TaskStatus.EXECUTING,
        )
        return updated