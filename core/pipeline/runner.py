"""平台运行器：契约校验 → 阶段执行 → 规则评估 → 门禁 → 证据 → 报告 → 打包。

运行器保证证据语义：没执行的检查是 NOT_VERIFIED，过期的旧证据是 STALE，
只有判定为 PASS 才生成交付包。
"""

from __future__ import annotations

import json
import secrets
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable

from core import __version__
from core.contracts import ContractRegistry, parse_ref
from core.delivery import Deliverable, DeliveryError, PackageRequest, Packager, ZipPackager
from core.evidence import (
    ERROR,
    EVIDENCE_CONTRACT,
    FAIL,
    KIND_CONTRACT,
    KIND_GATE,
    KIND_STAGE,
    PASS,
    Check,
    Evidence,
    code_identity,
    compute_verdict,
    coverage_checks,
    delivery_decision,
    failed,
    not_verified,
    passed,
    supersede_previous,
)
from core.hashing import sha256_bytes
from core.paths import display_path
from core.reporting import ReportSection, render_report
from core.rules import Evaluator, MissingData, RuleContext, RuleEngine, RulePack, RulePackError, load_rule_pack

REPORT_NAME = "report.html"


class InputError(ValueError):
    """输入无法用于运行（文件、JSON、契约版本或规则包的问题）。"""


@dataclass(frozen=True)
class Artifact:
    name: str
    role: str
    media_type: str
    path: Path
    sha256: str
    bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "media_type": self.media_type,
            "sha256": self.sha256,
            "bytes": self.bytes,
        }


@dataclass(frozen=True)
class Document:
    """垂直额外生成的交付文档（如 Word）。随证据登记，并进入交付包。"""

    name: str
    role: str
    media_type: str
    content: bytes


class RunContext:
    """阶段运行时拿到的上下文：输入、规则包、输出目录与前序阶段的产物。"""

    def __init__(
        self,
        *,
        run_id: str,
        created_at: str,
        out_dir: Path,
        design: Mapping[str, Any],
        rule_pack: RulePack,
        registry: ContractRegistry,
    ) -> None:
        self.run_id = run_id
        self.created_at = created_at
        self.out_dir = out_dir
        self.design = design
        self.rule_pack = rule_pack
        self.registry = registry
        self.data: dict[str, Any] = {}

    def require(self, *keys: str) -> tuple[Any, ...]:
        missing = [key for key in keys if key not in self.data]
        if missing:
            raise MissingData("前置阶段未产出：" + "、".join(missing))
        return tuple(self.data[key] for key in keys)

    def write_artifact(self, name: str, role: str, media_type: str, content: str | bytes) -> Artifact:
        if Path(name).name != name:
            raise ValueError(f"产物名必须是纯文件名：{name!r}")
        data = content.encode("utf-8") if isinstance(content, str) else content
        path = self.out_dir / name
        path.write_bytes(data)
        return Artifact(name=name, role=role, media_type=media_type, path=path, sha256=sha256_bytes(data), bytes=len(data))


@dataclass
class StageOutput:
    """阶段产物。

    ``data`` 供后续阶段与规则使用；``contract_data`` 是用于契约校验的可序列化视图，
    缺省时直接用 ``data``。
    """

    data: Any = None
    checks: list[Check] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    contract_data: Any = None


@dataclass(frozen=True)
class Stage:
    id: str
    title: str
    produces: str  # 写入 RunContext.data 的键名
    run: Callable[[RunContext], StageOutput]
    output_contract: str | None = None


@runtime_checkable
class Vertical(Protocol):
    """行业垂直必须提供的接口（详见 docs/ADDING-A-VERTICAL.md）。"""

    name: str
    version: str
    title: str
    input_contract: str
    contract_directory: Path
    default_rule_pack: Path

    def stages(self) -> Sequence[Stage]: ...

    def rule_evaluators(self) -> Mapping[str, Evaluator]: ...

    def report_sections(self, ctx: RunContext) -> Sequence[ReportSection]: ...


@dataclass
class RunResult:
    run_id: str
    out_dir: Path
    verdict: str
    evidence_path: Path
    evidence: dict[str, Any]
    artifacts: list[Artifact]
    packaged: bool
    manifest_path: Path | None
    package_path: Path | None
    stale_evidence_path: Path | None


def _write_evidence(path: Path, evidence: Evidence, registry: ContractRegistry) -> None:
    data = evidence.to_dict()
    issues = registry.validate(parse_ref(EVIDENCE_CONTRACT), data)
    if issues:
        raise RuntimeError("生成的证据不符合契约（平台内部错误）：" + "；".join(str(issue) for issue in issues[:5]))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_vertical(
    vertical: Vertical,
    input_path: Path,
    out_dir: Path,
    *,
    rule_pack_path: Path | None = None,
    registry: ContractRegistry | None = None,
    design: Any = None,
    now: datetime | None = None,
    run_id: str | None = None,
    packager: Packager | None = None,
) -> RunResult:
    moment = now or datetime.now(timezone.utc)
    created_at = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = run_id or f"{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"

    try:
        raw = input_path.read_bytes()
    except OSError as exc:
        raise InputError(f"无法读取输入 {input_path}：{exc}") from exc
    if design is None:
        try:
            design = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InputError(f"输入不是合法的 JSON：{exc}") from exc

    registry = registry or ContractRegistry.with_core_contracts()
    registry.add_directory(vertical.contract_directory)
    try:
        pack = load_rule_pack(rule_pack_path or vertical.default_rule_pack, registry)
    except RulePackError as exc:
        raise InputError(str(exc)) from exc
    if pack.vertical != vertical.name:
        raise InputError(f"规则包 {pack.ref} 属于垂直 {pack.vertical!r}，不能用于 {vertical.name!r}")

    out_dir.mkdir(parents=True, exist_ok=True)
    stale_path = supersede_previous(out_dir, run_id, created_at)

    ctx = RunContext(
        run_id=run_id, created_at=created_at, out_dir=out_dir, design=design, rule_pack=pack, registry=registry
    )
    stages = list(vertical.stages())
    declared_contracts = [vertical.input_contract] + [s.output_contract for s in stages if s.output_contract]
    checks: list[Check] = []
    artifacts: list[Artifact] = []

    # 1. 输入契约
    input_contract_id = f"contract:{vertical.input_contract}"
    claimed = design.get("contract") if isinstance(design, dict) else None
    if claimed != vertical.input_contract:
        checks.append(
            failed(
                input_contract_id,
                KIND_CONTRACT,
                f"输入声明的契约为 {claimed!r}，与垂直要求的 {vertical.input_contract} 不一致",
                measured={"declared": claimed, "required": vertical.input_contract},
            )
        )
    else:
        issues = registry.validate(parse_ref(vertical.input_contract), design)
        if issues:
            checks.append(
                failed(
                    input_contract_id,
                    KIND_CONTRACT,
                    f"输入不符合契约 {vertical.input_contract}：{len(issues)} 处违规",
                    measured={"violations": len(issues)},
                    details={"issues": [issue.to_dict() for issue in issues[:50]]},
                )
            )
        else:
            checks.append(
                passed(input_contract_id, KIND_CONTRACT, f"输入符合契约 {vertical.input_contract}", measured={"violations": 0})
            )
    blocked: str | None = None if checks[-1].status == PASS else "输入未通过契约校验"

    # 2. 阶段：每一步都过契约门禁，前一步失败则后续阶段不执行
    for stage in stages:
        contract_id = f"contract:{stage.output_contract}" if stage.output_contract else None
        if blocked:
            checks.append(not_verified(f"stage:{stage.id}", KIND_STAGE, f"阶段未执行：{blocked}"))
            if contract_id:
                checks.append(not_verified(contract_id, KIND_CONTRACT, f"阶段 {stage.id} 未执行，产物未校验"))
            continue
        try:
            output = stage.run(ctx)
        except Exception as exc:
            checks.append(
                failed(
                    f"stage:{stage.id}",
                    KIND_STAGE,
                    f"阶段执行异常：{type(exc).__name__}: {exc}",
                    details={"traceback": traceback.format_exc(limit=5)},
                )
            )
            blocked = f"阶段 {stage.id} 执行异常"
            if contract_id:
                checks.append(not_verified(contract_id, KIND_CONTRACT, f"阶段 {stage.id} 异常，产物未校验"))
            continue

        checks.extend(output.checks)
        artifacts.extend(output.artifacts)
        first_failure = next((c for c in output.checks if c.status == FAIL and c.severity == ERROR), None)
        if first_failure:
            blocked = f"阶段 {stage.id} 的不变量 {first_failure.id} 未通过"
        if contract_id:
            if blocked:
                checks.append(not_verified(contract_id, KIND_CONTRACT, f"阶段 {stage.id} 未通过，产物未校验"))
            else:
                view = output.data if output.contract_data is None else output.contract_data
                issues = registry.validate(parse_ref(stage.output_contract), view)
                if issues:
                    checks.append(
                        failed(
                            contract_id,
                            KIND_CONTRACT,
                            f"阶段 {stage.id} 的产物不符合契约 {stage.output_contract}：{len(issues)} 处违规",
                            measured={"violations": len(issues)},
                            details={"issues": [issue.to_dict() for issue in issues[:50]]},
                        )
                    )
                    blocked = f"阶段 {stage.id} 的产物未通过契约校验"
                else:
                    checks.append(
                        passed(contract_id, KIND_CONTRACT, f"阶段 {stage.id} 的产物符合契约 {stage.output_contract}", measured={"violations": 0})
                    )
        if not blocked:
            ctx.data[stage.produces] = output.data

    # 3. 规则评估（规则包 × 垂直评估器）
    checks.extend(RuleEngine(vertical.rule_evaluators()).evaluate(pack, RuleContext(design=design, data=ctx.data)))

    # 4. 门禁：覆盖检查；报告章节异常同样记为未通过
    checks.extend(coverage_checks(pack, checks, declared_contracts))
    sections: list[ReportSection] = []
    try:
        sections = list(vertical.report_sections(ctx))
    except Exception as exc:
        checks.append(failed("gate:report", KIND_GATE, f"报告章节生成异常：{type(exc).__name__}: {exc}"))

    # 5. 证据、交付文档、报告
    verdict = compute_verdict(checks)
    evidence = Evidence(
        run_id=run_id,
        created_at=created_at,
        tool={"name": "product-forge", "version": __version__},
        vertical={"name": vertical.name, "version": vertical.version},
        code=code_identity(),
        input={
            "path": display_path(input_path),
            "sha256": sha256_bytes(raw),
            "bytes": len(raw),
            "contract": vertical.input_contract,
        },
        rule_pack={
            "id": pack.id,
            "version": pack.version,
            "sha256": pack.sha256,
            "path": pack.path,
            "enabled": pack.enabled_count,
            "disabled": pack.disabled_count,
        },
        checks=checks,
        delivery=delivery_decision(verdict),
        verdict=verdict,
    )
    # 先登记各阶段已有的产物，后续生成的文档与报告才能列出它们
    evidence.artifacts = [artifact.to_dict() for artifact in artifacts]

    # 交付文档由垂直按需提供（Vertical.document，可选）；生成失败记为未通过
    builder = getattr(vertical, "document", None)
    if builder is not None:
        try:
            document = builder(ctx, evidence.to_dict())
        except Exception as exc:
            checks.append(failed("gate:document", KIND_GATE, f"交付文档生成异常：{type(exc).__name__}: {exc}"))
        else:
            if document is not None:
                artifacts.append(ctx.write_artifact(document.name, document.role, document.media_type, document.content))
    evidence.verdict = compute_verdict(checks)
    evidence.delivery = delivery_decision(evidence.verdict)
    evidence.artifacts = [artifact.to_dict() for artifact in artifacts]

    report = render_report(title=f"{vertical.title}交付报告", evidence=evidence.to_dict(), sections=sections)
    artifacts.append(ctx.write_artifact(REPORT_NAME, "report", "text/html", report))
    evidence.artifacts = [artifact.to_dict() for artifact in artifacts]
    evidence_path = out_dir / "evidence.json"
    _write_evidence(evidence_path, evidence, registry)

    # 6. 交付打包：只有 PASS 才打包
    manifest_path: Path | None = None
    package_path: Path | None = None
    if evidence.verdict == PASS:
        request = PackageRequest(
            out_dir=out_dir,
            run_id=run_id,
            created_at=created_at,
            vertical=evidence.vertical,
            verdict=evidence.verdict,
            evidence_name=evidence_path.name,
            evidence_sha256=sha256_bytes(evidence_path.read_bytes()),
            evidence_bytes=evidence_path.stat().st_size,
            items=[
                Deliverable(
                    name=artifact.name,
                    path=artifact.path,
                    role=artifact.role,
                    media_type=artifact.media_type,
                    sha256=artifact.sha256,
                    bytes=artifact.bytes,
                )
                for artifact in artifacts
            ],
        )
        try:
            packaged = (packager or ZipPackager(registry)).package(request)
        except (DeliveryError, OSError) as exc:
            checks.append(failed("gate:packaging", KIND_GATE, f"交付打包失败：{exc}"))
            evidence.verdict = compute_verdict(checks)
            evidence.delivery = delivery_decision(evidence.verdict)
            _write_evidence(evidence_path, evidence, registry)
        else:
            manifest_path, package_path = packaged.manifest_path, packaged.package_path

    return RunResult(
        run_id=run_id,
        out_dir=out_dir,
        verdict=evidence.verdict,
        evidence_path=evidence_path,
        evidence=evidence.to_dict(),
        artifacts=artifacts,
        packaged=package_path is not None,
        manifest_path=manifest_path,
        package_path=package_path,
        stale_evidence_path=stale_path,
    )
