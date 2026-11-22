# src/agents/core/model_admission_service.py
"""模型准入服务（PRD 3.2 验证条件 3）。

在工具调用前对输入进行契约校验，未通过则拒绝执行。

设计说明（v0.8.1）：
- 当前只做 ELIGIBLE / INELIGIBLE 两态；契约不通过 → 抛 MODEL_INELIGIBLE
- NEEDS_REVIEW 分支未启用（后续由 ApprovalType.MODEL_ELIGIBILITY 承载）
- 校验结果不落库，由调用方写入 audit delta
- 未注册契约的工具默认放行（向后兼容；decision.contract_version 为 None）
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from .errors import AgentError, AgentErrorCode
from .model_input_contract import get_contract


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AdmissionOutcome(str, Enum):
    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"


@dataclass(frozen=True)
class ContractViolation:
    field: str
    rule: str
    observed: Optional[Any]
    expected: Optional[str]
    message: str

    def to_dict(self) -> dict:
        return {
            "field": self.field,
            "rule": self.rule,
            "observed": str(self.observed)[:200] if self.observed is not None else None,
            "expected": self.expected,
            "message": self.message,
        }


@dataclass
class AdmissionDecision:
    outcome: AdmissionOutcome
    tool_id: str
    tool_version: str
    contract_version: Optional[str]
    violations: List[ContractViolation] = field(default_factory=list)
    evaluated_at: str = field(default_factory=_utc_now_iso)

    @property
    def allowed(self) -> bool:
        return self.outcome == AdmissionOutcome.ELIGIBLE

    def to_dict(self) -> dict:
        return {
            "outcome": self.outcome.value,
            "tool_id": self.tool_id,
            "tool_version": self.tool_version,
            "contract_version": self.contract_version,
            "violations": [v.to_dict() for v in self.violations],
            "evaluated_at": self.evaluated_at,
        }


class ModelAdmissionService:
    """模型准入服务。

    集成方式：
        admission = service.evaluate(tool_id=..., tool_version=...,
                                     payload=..., context_snapshot=...)
        if not admission.allowed:
            raise AgentError(MODEL_INELIGIBLE, ..., details=admission.to_dict())

    或者直接：
        service.require(...)   # 违规时直接抛 MODEL_INELIGIBLE
    """

    def evaluate(
        self,
        *,
        tool_id: str,
        tool_version: str,
        payload: Dict[str, Any],
        context_snapshot: Optional[Any] = None,
    ) -> AdmissionDecision:
        contract = get_contract(tool_id, tool_version)
        if contract is None:
            return AdmissionDecision(
                outcome=AdmissionOutcome.ELIGIBLE,
                tool_id=tool_id,
                tool_version=tool_version,
                contract_version=None,
            )

        violations: List[ContractViolation] = []

        # 1. 字段级校验
        for rule in contract.required_fields:
            value = (payload or {}).get(rule.name)
            ok, err = rule.matches(value)
            if not ok:
                violations.append(ContractViolation(
                    field=rule.name,
                    rule=f"{rule.type_}{'/required' if rule.required else ''}",
                    observed=value,
                    expected=rule.description or rule.pattern or ",".join(sorted(rule.enum_values)),
                    message=err or "不满足字段契约",
                ))

        # 2. 日期区间校验
        if contract.date_range_fields:
            a_name, b_name = contract.date_range_fields
            a = (payload or {}).get(a_name)
            b = (payload or {}).get(b_name)
            if a and b:
                try:
                    da = datetime.strptime(str(a), "%Y-%m-%d").date()
                    db = datetime.strptime(str(b), "%Y-%m-%d").date()
                    if da > db:
                        violations.append(ContractViolation(
                            field=f"{a_name}..{b_name}",
                            rule="date_range",
                            observed=f"{a} > {b}",
                            expected=f"{a_name} <= {b_name}",
                            message="起始日期不能晚于结束日期",
                        ))
                except ValueError:
                    pass  # 字段级校验已捕获格式错误

        # 3. 来源数量
        if contract.min_source_count > 0 and context_snapshot is not None:
            source_items = getattr(context_snapshot, "source_items", []) or []
            if len(source_items) < contract.min_source_count:
                violations.append(ContractViolation(
                    field="context_snapshot.source_items",
                    rule="min_source_count",
                    observed=len(source_items),
                    expected=f">= {contract.min_source_count}",
                    message=f"来源数量不足（当前 {len(source_items)}，需至少 {contract.min_source_count}）",
                ))

        # 4. trust_level 白名单
        if contract.allowed_trust_levels and context_snapshot is not None:
            source_items = getattr(context_snapshot, "source_items", []) or []
            for item in source_items:
                lvl = getattr(item, "trust_level", None)
                if lvl is not None and lvl not in contract.allowed_trust_levels:
                    violations.append(ContractViolation(
                        field=f"context_snapshot.source_items[{getattr(item, 'item_id', '?')}]",
                        rule="trust_level",
                        observed=lvl.value if hasattr(lvl, "value") else str(lvl),
                        expected=", ".join(sorted(t.value for t in contract.allowed_trust_levels)),
                        message="来源信任等级不在契约允许范围内",
                    ))

        outcome = (
            AdmissionOutcome.ELIGIBLE if not violations
            else AdmissionOutcome.INELIGIBLE
        )
        return AdmissionDecision(
            outcome=outcome,
            tool_id=tool_id,
            tool_version=tool_version,
            contract_version=contract.contract_version,
            violations=violations,
        )

    def require(
        self,
        *,
        tool_id: str,
        tool_version: str,
        payload: Dict[str, Any],
        context_snapshot: Optional[Any] = None,
        correlation_id: Optional[str] = None,
    ) -> AdmissionDecision:
        decision = self.evaluate(
            tool_id=tool_id,
            tool_version=tool_version,
            payload=payload,
            context_snapshot=context_snapshot,
        )
        if not decision.allowed:
            raise AgentError(
                AgentErrorCode.MODEL_INELIGIBLE,
                "模型输入契约未通过",
                correlation_id=correlation_id,
                details=decision.to_dict(),
            )
        return decision