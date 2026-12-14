"""规则引擎：把规则包里的每条规则交给垂直注册的评估器执行。

规则包决定“查什么、阈值多少、多严重”，评估器决定“怎么查”。
评估器缺失、评估器出错、前置数据缺失时，结果一律是 NOT_VERIFIED。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from core.evidence.model import FAIL, KIND_RULE, NOT_VERIFIED, PASS, SKIPPED, Check

from .pack import Rule, RulePack


class MissingData(LookupError):
    """评估所需的前置阶段产物缺失。"""


@dataclass(frozen=True)
class RuleContext:
    design: Mapping[str, Any]
    data: Mapping[str, Any]

    def require(self, *keys: str) -> tuple[Any, ...]:
        missing = [key for key in keys if key not in self.data]
        if missing:
            raise MissingData("前置阶段未产出：" + "、".join(missing))
        return tuple(self.data[key] for key in keys)


@dataclass(frozen=True)
class RuleOutcome:
    status: str
    message: str
    measured: Any = None
    details: Mapping[str, Any] | None = None


Evaluator = Callable[[Rule, RuleContext], RuleOutcome]


class RuleEngine:
    def __init__(self, evaluators: Mapping[str, Evaluator]) -> None:
        self._evaluators = dict(evaluators)

    def evaluate(self, pack: RulePack, context: RuleContext) -> list[Check]:
        checks: list[Check] = []
        for rule in pack.rules:
            base = {
                "id": rule.id,
                "kind": KIND_RULE,
                "severity": rule.severity,
                "threshold": rule.threshold,
                "source": pack.ref,
                "explain": rule.explain,
            }
            if not rule.enabled:
                checks.append(Check(status=SKIPPED, message="规则已在规则包中停用，未执行", **base))
                continue
            evaluator = self._evaluators.get(rule.id)
            if evaluator is None:
                checks.append(Check(status=NOT_VERIFIED, message="规则包声明了该规则，但当前垂直没有对应评估器", **base))
                continue
            try:
                outcome = evaluator(rule, context)
            except MissingData as exc:
                checks.append(Check(status=NOT_VERIFIED, message=str(exc), **base))
                continue
            except Exception as exc:  # 评估器出错时结论未知，不能当作通过
                checks.append(Check(status=NOT_VERIFIED, message=f"评估器异常：{type(exc).__name__}: {exc}", **base))
                continue
            if outcome.status not in (PASS, FAIL, NOT_VERIFIED):
                checks.append(Check(status=NOT_VERIFIED, message=f"评估器返回了非法状态 {outcome.status!r}", **base))
                continue
            checks.append(
                Check(
                    status=outcome.status,
                    message=outcome.message,
                    measured=outcome.measured,
                    details=outcome.details,
                    **base,
                )
            )
        return checks
