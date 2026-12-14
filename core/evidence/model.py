"""证据模型：检查项、判定与 evidence.json 的数据结构。

状态语义：
- PASS          检查实际执行且通过
- FAIL          检查实际执行且未通过
- NOT_VERIFIED  没有执行，或无法确认；绝不计为通过
- SKIPPED       规则在规则包中被停用
- STALE         证据已不对应当前状态（见 freshness.py）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

PASS = "PASS"
FAIL = "FAIL"
NOT_VERIFIED = "NOT_VERIFIED"
SKIPPED = "SKIPPED"
STALE = "STALE"
STATUSES = (PASS, FAIL, NOT_VERIFIED, SKIPPED, STALE)
VERDICTS = (PASS, FAIL, NOT_VERIFIED)

ERROR = "error"
WARNING = "warning"
INFO = "info"
SEVERITIES = (ERROR, WARNING, INFO)

KIND_CONTRACT = "contract"
KIND_RULE = "rule"
KIND_INVARIANT = "invariant"
KIND_STAGE = "stage"
KIND_GATE = "gate"
KINDS = (KIND_CONTRACT, KIND_RULE, KIND_INVARIANT, KIND_STAGE, KIND_GATE)

FRESH = "FRESH"

EVIDENCE_CONTRACT = "evidence@1.0.0"


@dataclass(frozen=True)
class Check:
    id: str
    kind: str
    status: str
    severity: str
    message: str
    measured: Any = None
    threshold: Any = None
    source: str | None = None
    explain: str | None = None
    details: Mapping[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "severity": self.severity,
            "message": self.message,
            "measured": self.measured,
            "threshold": self.threshold,
            "source": self.source,
            "explain": self.explain,
            "details": dict(self.details) if self.details is not None else None,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Check":
        return cls(
            id=data["id"],
            kind=data["kind"],
            status=data["status"],
            severity=data["severity"],
            message=data["message"],
            measured=data.get("measured"),
            threshold=data.get("threshold"),
            source=data.get("source"),
            explain=data.get("explain"),
            details=data.get("details"),
        )


def _check(check_id: str, kind: str, status: str, message: str, severity: str, **kwargs: Any) -> Check:
    return Check(id=check_id, kind=kind, status=status, severity=severity, message=message, **kwargs)


def passed(check_id: str, kind: str, message: str, *, severity: str = ERROR, **kwargs: Any) -> Check:
    return _check(check_id, kind, PASS, message, severity, **kwargs)


def failed(check_id: str, kind: str, message: str, *, severity: str = ERROR, **kwargs: Any) -> Check:
    return _check(check_id, kind, FAIL, message, severity, **kwargs)


def not_verified(check_id: str, kind: str, message: str, *, severity: str = ERROR, **kwargs: Any) -> Check:
    return _check(check_id, kind, NOT_VERIFIED, message, severity, **kwargs)


def compute_verdict(checks: Iterable[Check]) -> str:
    """判定规则：error 级的 FAIL → FAIL；其次 error 级的 NOT_VERIFIED → NOT_VERIFIED；否则 PASS。

    warning / info 级的问题只记录，不阻断交付。
    """
    blocking_fail = False
    unverified = False
    for check in checks:
        if check.severity != ERROR:
            continue
        if check.status == FAIL:
            blocking_fail = True
        elif check.status == NOT_VERIFIED:
            unverified = True
    if blocking_fail:
        return FAIL
    return NOT_VERIFIED if unverified else PASS


@dataclass
class Evidence:
    run_id: str
    created_at: str
    tool: dict[str, Any]
    vertical: dict[str, Any]
    code: dict[str, Any]
    input: dict[str, Any]
    rule_pack: dict[str, Any]
    checks: list[Check] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    delivery: dict[str, Any] = field(default_factory=dict)
    verdict: str = NOT_VERIFIED
    freshness: str = FRESH
    stale: dict[str, Any] | None = None

    def counts(self) -> dict[str, int]:
        return {status: sum(1 for check in self.checks if check.status == status) for status in STATUSES}

    @property
    def effective_status(self) -> str:
        """对外的有效状态：过期证据一律是 STALE，不会显示为 PASS。"""
        return STALE if self.freshness != FRESH else self.verdict

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract": EVIDENCE_CONTRACT,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "freshness": self.freshness,
            "stale": self.stale,
            "verdict": self.verdict,
            "tool": dict(self.tool),
            "vertical": dict(self.vertical),
            "code": dict(self.code),
            "input": dict(self.input),
            "rule_pack": dict(self.rule_pack),
            "summary": self.counts(),
            "checks": [check.to_dict() for check in self.checks],
            "artifacts": [dict(artifact) for artifact in self.artifacts],
            "delivery": dict(self.delivery),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Evidence":
        return cls(
            run_id=data["run_id"],
            created_at=data["created_at"],
            tool=dict(data["tool"]),
            vertical=dict(data["vertical"]),
            code=dict(data["code"]),
            input=dict(data["input"]),
            rule_pack=dict(data["rule_pack"]),
            checks=[Check.from_dict(item) for item in data["checks"]],
            artifacts=[dict(item) for item in data["artifacts"]],
            delivery=dict(data["delivery"]),
            verdict=data["verdict"],
            freshness=data["freshness"],
            stale=data.get("stale"),
        )
