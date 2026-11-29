# src/agents/core/relation_change_service.py
"""关系变更申请与双人确认服务。"""
from datetime import datetime, timezone, timedelta
from typing import Callable, Optional
from uuid import uuid4

from .errors import AgentError, AgentErrorCode
from .models import RelationChangeRequest, RelationRequestStatus, utc_now_iso


class RelationChangeService:
    def __init__(self, *, driver, audit_writer: Callable[..., str]) -> None:
        self.driver = driver
        self.audit_writer = audit_writer

    def create_request(
        self, *, source_id: str, target_id: str, relation_type: str, requested_by: str
    ) -> RelationChangeRequest:
        if relation_type != "TARGETS_PATHOGEN":
            raise AgentError(AgentErrorCode.TOOL_INPUT_INVALID, "当前仅支持 TARGETS_PATHOGEN 关系")

        req_id = f"REQ-{uuid4().hex[:12].upper()}"
        corr_id = f"CORR-{uuid4().hex[:12].upper()}"
        
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(days=7)).isoformat() # 🌟 默认 7 天过期
        
        with self.driver.session() as s:
            s.run("""
                CREATE (r:RelationChangeRequest {
                    request_id: $req_id,
                    source_id: $source_id,
                    target_id: $target_id,
                    relation_type: $relation_type,
                    requested_by: $requested_by,
                    status: $status,
                    created_at: $created_at,
                    expires_at: $expires_at,
                    correlation_id: $corr_id
                })
            """, req_id=req_id, source_id=source_id, target_id=target_id,
                 relation_type=relation_type, requested_by=requested_by,
                 status=RelationRequestStatus.PENDING_REVIEW.value,
                 created_at=now.isoformat(), expires_at=expires_at, corr_id=corr_id)

        self.audit_writer(
            action_type="RELATION_REQUEST_CREATE",
            object_type="RelationChangeRequest",
            object_id=req_id,
            actor_id=requested_by,
            correlation_id=corr_id,
            delta={"source_id": source_id, "target_id": target_id, "relation_type": relation_type},
            reason="发起关系变更申请",
        )
        
        return RelationChangeRequest(
            request_id=req_id, source_id=source_id, target_id=target_id,
            relation_type=relation_type, requested_by=requested_by,
            status=RelationRequestStatus.PENDING_REVIEW, expires_at=expires_at, correlation_id=corr_id
        )

    def approve_request(self, *, request_id: str, approver_id: str) -> str:
        """双人确认逻辑：审批人不能是申请人，且必须有两人审批。"""
        with self.driver.session() as s:
            rec = s.run("""
                MATCH (r:RelationChangeRequest {request_id: $req_id})
                RETURN r.requested_by AS req_by, r.status AS status,
                       r.first_approver AS fa, r.correlation_id AS corr_id,
                       r.expires_at AS expires_at
            """, req_id=request_id).single()

            if not rec:
                raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "申请不存在")
            if rec["status"] != RelationRequestStatus.PENDING_REVIEW.value:
                raise AgentError(AgentErrorCode.INVALID_STATE_TRANSITION, "当前状态不可审批")
                
            if rec["expires_at"] and datetime.fromisoformat(rec["expires_at"]) < datetime.now(timezone.utc):
                raise AgentError(AgentErrorCode.INVALID_STATE_TRANSITION, "申请已过期，无法审批")
                
            if approver_id == rec["req_by"]:
                raise AgentError(AgentErrorCode.PERMISSION_DENIED, "不能审批自己发起的申请")

            first_approver = rec["fa"]
            corr_id = rec["corr_id"]

            if not first_approver:
                # 第一人审批
                s.run("""
                    MATCH (r:RelationChangeRequest {request_id: $req_id})
                    SET r.first_approver = $approver
                """, req_id=request_id, approver=approver_id)
                msg = "第一人审批通过，等待第二人确认"
            elif first_approver != approver_id:
                # 第二人审批（双人确认完成，状态变为 APPROVED）
                s.run("""
                    MATCH (r:RelationChangeRequest {request_id: $req_id})
                    SET r.second_approver = $approver, r.status = $status
                """, req_id=request_id, approver=approver_id, status=RelationRequestStatus.APPROVED.value)
                msg = "双人确认完成，等待事务写入"
            else:
                raise AgentError(AgentErrorCode.PERMISSION_DENIED, "不能由同一个人进行二次确认")

        self.audit_writer(
            action_type="RELATION_REQUEST_APPROVE",
            object_type="RelationChangeRequest",
            object_id=request_id,
            actor_id=approver_id,
            correlation_id=corr_id,
            reason=f"关系变更审批：{msg}",
        )
        return msg

    def execute_request(self, *, request_id: str, executor_id: str) -> str:
        """事务执行：将 APPROVED 的申请写入图谱。"""
        with self.driver.session() as s:
            # 1. 检查状态
            rec = s.run("""
                MATCH (r:RelationChangeRequest {request_id: $req_id})
                RETURN r.status AS status, r.source_id AS source_id,
                       r.target_id AS target_id, r.relation_type AS rel_type,
                       r.correlation_id AS corr_id, r.expires_at AS expires_at
            """, req_id=request_id).single()

            if not rec:
                raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "申请不存在")
            if rec["status"] != RelationRequestStatus.APPROVED.value:
                raise AgentError(AgentErrorCode.INVALID_STATE_TRANSITION, "只有 APPROVED 状态可以执行")
            if rec["expires_at"] and datetime.fromisoformat(rec["expires_at"]) < datetime.now(timezone.utc):
                raise AgentError(AgentErrorCode.INVALID_STATE_TRANSITION, "申请已过期，禁止执行")

            source_id = rec["source_id"]
            target_id = rec["target_id"]
            rel_type = rec["rel_type"]
            corr_id = rec["corr_id"]

            # 2. 开启事务写入
            def write_relation_tx(tx):
                # 幂等性检查：防止重复建关系
                exist = tx.run(f"""
                    MATCH (s {{program_id: $source_id}})-[r:{rel_type}]->(t {{pathogen_id: $target_id}})
                    RETURN r LIMIT 1
                """, source_id=source_id, target_id=target_id).single()
                
                if not exist:
                    tx.run(f"""
                        MATCH (s:DevelopmentProgram {{program_id: $source_id}})
                        MATCH (t:Pathogen {{pathogen_id: $target_id}})
                        MERGE (s)-[:{rel_type}]->(t)
                    """, source_id=source_id, target_id=target_id)

                # 更新申请状态
                tx.run("""
                    MATCH (r:RelationChangeRequest {request_id: $req_id})
                    SET r.status = $status, r.executed_at = $now
                """, req_id=request_id, status=RelationRequestStatus.EXECUTED.value, now=utc_now_iso())

            # 执行事务
            s.execute_write(write_relation_tx)

        # 3. 记录审计
        self.audit_writer(
            action_type="RELATION_EXECUTE",
            object_type="RelationChangeRequest",
            object_id=request_id,
            actor_id=executor_id,
            correlation_id=corr_id,
            delta={"source_id": source_id, "target_id": target_id, "relation_type": rel_type},
            reason="关系正式写入图谱",
        )
        return "关系已成功写入图谱"

    def withdraw_request(self, *, request_id: str, requested_by: str) -> str:
        """撤回关系变更申请。"""
        with self.driver.session() as s:
            rec = s.run("""
                MATCH (r:RelationChangeRequest {request_id: $req_id})
                RETURN r.requested_by AS req_by, r.status AS status, r.correlation_id AS corr_id
            """, req_id=request_id).single()

            if not rec:
                raise AgentError(AgentErrorCode.TASK_NOT_FOUND, "申请不存在")
            if rec["req_by"] != requested_by:
                raise AgentError(AgentErrorCode.PERMISSION_DENIED, "只能撤回自己发起的申请")
            if rec["status"] not in {RelationRequestStatus.PENDING_REVIEW.value, RelationRequestStatus.APPROVED.value}:
                raise AgentError(AgentErrorCode.INVALID_STATE_TRANSITION, "只能撤回处于待审批或已批准（未执行）状态的申请")
            
            s.run("""
                MATCH (r:RelationChangeRequest {request_id: $req_id})
                SET r.status = $status
            """, req_id=request_id, status=RelationRequestStatus.WITHDRAWN.value)

        self.audit_writer(
            action_type="RELATION_REQUEST_WITHDRAW",
            object_type="RelationChangeRequest",
            object_id=request_id,
            actor_id=requested_by,
            correlation_id=rec["corr_id"],
            reason="发起人撤回申请",
        )
        return "申请已成功撤回"