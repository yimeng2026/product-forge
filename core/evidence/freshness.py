"""证据时效性：证据是否仍然对应当前的产物、输入、规则包与代码。

证据只在生成那一刻是新鲜的。之后任何一项变了，旧证据都必须被视为 STALE，
不能继续当作通过。``forge verify`` 用这里的方法复核。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry, parse_ref
from core.hashing import sha256_file
from core.paths import platform_root, resolve_path

from .model import EVIDENCE_CONTRACT, NOT_VERIFIED, PASS, STALE

OK = "OK"
UNKNOWN = "UNKNOWN"
FRESH = "FRESH"

MANIFEST_CONTRACT = "manifest@1.0.0"
PACKAGE_NAME = "delivery.zip"


def source_fingerprint() -> str:
    """平台源码指纹：core/ 与 verticals/ 下全部文件内容的摘要。"""
    root = platform_root()
    digest = hashlib.sha256()
    for package in ("core", "verticals"):
        for path in sorted(candidate for candidate in (root / package).rglob("*") if candidate.is_file()):
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
            digest.update(sha256_file(path).encode("ascii") + b"\n")
    return digest.hexdigest()


def _git(root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-c", f"safe.directory={root}", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def git_state(root: Path) -> dict[str, Any]:
    """当前 commit 与工作树是否含未提交改动；不在 git 仓库中时均为 None。"""
    commit = _git(root, "rev-parse", "HEAD")
    if not commit:
        return {"commit": None, "dirty": None}
    status = _git(root, "status", "--porcelain", "--untracked-files=no")
    return {"commit": commit, "dirty": bool(status)}


def code_identity() -> dict[str, Any]:
    return {**git_state(platform_root()), "source_sha256": source_fingerprint()}


@dataclass(frozen=True)
class Dimension:
    name: str
    status: str  # OK | STALE | UNKNOWN
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


@dataclass(frozen=True)
class FreshnessReport:
    status: str  # FRESH | STALE | UNKNOWN
    dimensions: tuple[Dimension, ...]

    @property
    def problems(self) -> tuple[str, ...]:
        return tuple(f"{d.name}: {d.detail}" for d in self.dimensions if d.status != OK)

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "dimensions": [d.to_dict() for d in self.dimensions]}


def _artifacts_dimension(evidence: Mapping[str, Any], base_dir: Path) -> Dimension:
    missing: list[str] = []
    changed: list[str] = []
    for artifact in evidence.get("artifacts", []):
        name = artifact["name"]
        path = base_dir / name
        if not path.is_file():
            missing.append(name)
        elif sha256_file(path) != artifact["sha256"]:
            changed.append(name)
    if missing or changed:
        parts = []
        if missing:
            parts.append("产物缺失：" + "、".join(missing))
        if changed:
            parts.append("产物内容与证据不符：" + "、".join(changed))
        return Dimension("artifacts", STALE, "；".join(parts))
    return Dimension("artifacts", OK, f"{len(evidence.get('artifacts', []))} 个产物与证据一致")


def _file_dimension(name: str, recorded: Mapping[str, Any], override: Path | None) -> Dimension:
    path = override if override is not None else resolve_path(str(recorded.get("path", "")))
    if path is None or not path.is_file():
        return Dimension(name, UNKNOWN, f"找不到文件 {recorded.get('path')!r}，无法复核")
    if sha256_file(path) != recorded.get("sha256"):
        return Dimension(name, STALE, f"{recorded.get('path')} 的内容已变化")
    return Dimension(name, OK, f"{recorded.get('path')} 未变化")


def _code_dimension(evidence: Mapping[str, Any], code: Mapping[str, Any] | None) -> Dimension:
    recorded = evidence.get("code", {})
    current = code if code is not None else code_identity()
    recorded_fp = recorded.get("source_sha256")
    current_fp = current.get("source_sha256")
    if not recorded_fp or not current_fp:
        return Dimension("code", UNKNOWN, "缺少源码指纹，无法复核")
    if recorded_fp != current_fp:
        return Dimension("code", STALE, "平台源码已变化")
    recorded_commit = recorded.get("commit")
    current_commit = current.get("commit")
    if recorded_commit and current_commit and recorded_commit != current_commit:
        return Dimension("code", STALE, f"代码 commit 已变化：{recorded_commit[:12]} → {current_commit[:12]}")
    return Dimension("code", OK, "平台源码与 commit 未变化")


def check_freshness(
    evidence: Mapping[str, Any],
    *,
    base_dir: Path,
    input_path: Path | None = None,
    rule_pack_path: Path | None = None,
    code: Mapping[str, Any] | None = None,
) -> FreshnessReport:
    """对照当前状态复核证据。任一维度不符即 STALE；无法复核的维度为 UNKNOWN。"""
    dimensions = (
        _artifacts_dimension(evidence, base_dir),
        _file_dimension("input", evidence.get("input", {}), input_path),
        _file_dimension("rule_pack", evidence.get("rule_pack", {}), rule_pack_path),
        _code_dimension(evidence, code),
    )
    if any(dimension.status == STALE for dimension in dimensions):
        status = STALE
    elif any(dimension.status == UNKNOWN for dimension in dimensions):
        status = UNKNOWN
    else:
        status = FRESH
    return FreshnessReport(status=status, dimensions=dimensions)


@dataclass(frozen=True)
class VerifyReport:
    status: str  # PASS | FAIL | NOT_VERIFIED | STALE | INVALID | NOT_FOUND
    verdict: str | None
    freshness: str | None
    problems: tuple[str, ...]
    details: dict[str, Any]


def _manifest_problems(out_dir: Path, evidence: Mapping[str, Any], registry: ContractRegistry) -> list[str]:
    manifest_path = out_dir / "manifest.json"
    if not manifest_path.is_file():
        return []
    problems: list[str] = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifest.json 无法读取：{exc}"]
    problems.extend(
        f"manifest.json 不符合契约：{issue}" for issue in registry.validate(parse_ref(MANIFEST_CONTRACT), manifest)
    )
    recorded = manifest.get("evidence", {}).get("sha256")
    if recorded != sha256_file(out_dir / "evidence.json"):
        problems.append("manifest.json 记录的 evidence.json 摘要与文件不符")
    expected = {item["name"]: item["sha256"] for item in evidence.get("artifacts", [])}
    listed = {item["path"]: item["sha256"] for item in manifest.get("items", [])}
    if expected != listed:
        problems.append("manifest.json 的产物清单与 evidence.json 不一致")
    package_path = out_dir / manifest.get("package", PACKAGE_NAME)
    if not package_path.is_file():
        problems.append(f"交付包缺失：{package_path.name}")
    else:
        try:
            with zipfile.ZipFile(package_path) as archive:
                names = set(archive.namelist())
                if archive.testzip() is not None:
                    problems.append("交付包内容损坏")
        except zipfile.BadZipFile:
            problems.append("交付包不是有效的 zip 文件")
        else:
            required = set(expected) | {"evidence.json", "manifest.json"}
            if not required <= names:
                problems.append("交付包缺少文件：" + "、".join(sorted(required - names)))
    return problems


def verify_output(
    out_dir: Path,
    registry: ContractRegistry,
    *,
    input_path: Path | None = None,
    rule_pack_path: Path | None = None,
    code: Mapping[str, Any] | None = None,
) -> VerifyReport:
    """复核输出目录：证据是否完整、是否新鲜、交付包是否与证据一致。"""
    evidence_path = out_dir / "evidence.json"
    if not evidence_path.is_file():
        return VerifyReport("NOT_FOUND", None, None, ("缺少 evidence.json",), {})
    try:
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return VerifyReport("INVALID", None, None, (f"evidence.json 无法读取：{exc}",), {})
    if evidence.get("contract") != EVIDENCE_CONTRACT:
        return VerifyReport("INVALID", None, None, ("evidence.json 声明了不支持的契约版本",), {})
    issues = registry.validate(parse_ref(EVIDENCE_CONTRACT), evidence)
    if issues:
        return VerifyReport("INVALID", None, None, tuple(f"evidence.json 不符合契约：{issue}" for issue in issues), {})

    freshness = check_freshness(
        evidence, base_dir=out_dir, input_path=input_path, rule_pack_path=rule_pack_path, code=code
    )
    problems = list(freshness.problems)
    problems.extend(_manifest_problems(out_dir, evidence, registry))
    verdict = evidence["verdict"]
    details = {"run_id": evidence["run_id"], "freshness": freshness.to_dict(), "verdict": verdict}

    if freshness.status == STALE or evidence.get("freshness") == STALE:
        status = STALE
    elif freshness.status == UNKNOWN:
        status = NOT_VERIFIED
    elif verdict != PASS:
        status = verdict
    elif problems:
        status = NOT_VERIFIED
    else:
        status = PASS
    return VerifyReport(status, verdict, freshness.status, tuple(problems), details)


def supersede_previous(out_dir: Path, new_run_id: str, now: str) -> Path | None:
    """新一轮运行开始前，把输出目录里上一轮的证据标为 STALE 并撤下其交付包。

    返回被标记的旧证据路径；目录里没有旧证据时返回 None。
    上一轮产出的文件按旧证据/清单的记录删除，目录中的其他文件不动。
    """
    evidence_path = out_dir / "evidence.json"
    manifest_path = out_dir / "manifest.json"
    old: dict[str, Any] | None = None
    names: list[str] = []
    if evidence_path.is_file():
        try:
            old = json.loads(evidence_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old = None
        if not isinstance(old, dict):
            old = None
        else:
            names = [str(item.get("name", "")) for item in old.get("artifacts", [])]
    elif manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = None
        if isinstance(manifest, dict):
            names = [str(item.get("path", "")) for item in manifest.get("items", [])]

    for name in names:
        if name and Path(name).name == name:
            (out_dir / name).unlink(missing_ok=True)
    manifest_path.unlink(missing_ok=True)
    (out_dir / PACKAGE_NAME).unlink(missing_ok=True)

    if old is None:
        evidence_path.unlink(missing_ok=True)
        return None
    old["freshness"] = STALE
    old["stale"] = {"reason": "superseded", "since": now, "superseded_by": new_run_id}
    stale_path = out_dir / "evidence.stale.json"
    stale_path.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    evidence_path.unlink(missing_ok=True)
    return stale_path
