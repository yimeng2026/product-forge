"""证据：溯源字段、判定规则、时效性与 STALE 标记。"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

import core
from core.contracts import parse_ref
from core.evidence import (
    FAIL,
    NOT_VERIFIED,
    PASS,
    STALE,
    Check,
    Evidence,
    check_freshness,
    compute_verdict,
    sha256_file,
    supersede_previous,
    verify_output,
)
from core.pipeline import run_vertical

from conftest import REPO_ROOT, SAMPLE_PATH, checks_by_id, make_design

MOMENT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def check(status: str, severity: str = "error") -> Check:
    return Check(id=f"{status}-{severity}", kind="invariant", status=status, severity=severity, message="")


# ---- 判定规则 ---------------------------------------------------------------


def test_verdict_rules():
    assert compute_verdict([]) == PASS
    assert compute_verdict([check(PASS), check(NOT_VERIFIED, "warning"), check(FAIL, "info")]) == PASS
    assert compute_verdict([check(FAIL, "warning"), check(NOT_VERIFIED, "info")]) == PASS
    assert compute_verdict([check(PASS), check(NOT_VERIFIED)]) == NOT_VERIFIED
    assert compute_verdict([check(NOT_VERIFIED), check(FAIL, "warning")]) == NOT_VERIFIED
    assert compute_verdict([check(NOT_VERIFIED), check(FAIL)]) == FAIL


# ---- 溯源 -------------------------------------------------------------------


def test_evidence_records_provenance(sample_run, registry, vertical):
    evidence = sample_run.evidence
    assert evidence["contract"] == "evidence@1.0.0"
    assert evidence["created_at"].endswith("Z")
    assert evidence["freshness"] == "FRESH" and evidence["stale"] is None
    assert evidence["verdict"] == PASS
    assert evidence["vertical"] == {"name": "furniture", "version": "1.0.0"}
    # 从源码树运行时记为相对路径；非 editable 安装时平台根目录在 site-packages，记为绝对路径
    assert evidence["input"]["path"].endswith("verticals/furniture/samples/wardrobe.json")
    assert evidence["input"]["sha256"] == sha256_file(SAMPLE_PATH)
    assert evidence["input"]["contract"] == "design.furniture@1.0.0"
    assert evidence["rule_pack"]["id"] == "furniture-dfm"
    assert evidence["rule_pack"]["version"] == "1.0.0"
    assert evidence["rule_pack"]["sha256"] == sha256_file(vertical.default_rule_pack)
    assert (evidence["rule_pack"]["enabled"], evidence["rule_pack"]["disabled"]) == (15, 1)
    assert len(evidence["code"]["source_sha256"]) == 64
    if Path(core.__file__).resolve().is_relative_to(REPO_ROOT):
        # 平台代码就在仓库里：commit 等于 HEAD（仓库还没有提交时为 None）
        head = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
        assert evidence["code"]["commit"] == (head.stdout.strip() if head.returncode == 0 else None)
    else:
        # 非 editable 安装：平台代码在 site-packages，不在 git 仓库中，不记 commit
        assert evidence["code"]["commit"] is None
    assert evidence["summary"] == {"PASS": 32, "FAIL": 0, "NOT_VERIFIED": 0, "SKIPPED": 1, "STALE": 0}
    assert evidence["delivery"] == {"status": "PACKAGED", "reason": None}
    assert {item["name"] for item in evidence["artifacts"]} == {
        "cutlist.csv",
        "nesting.json",
        "nesting.svg",
        "quote.json",
        "quote.md",
        "product.docx",
        "report.html",
    } | {f"S{index}.dxf" for index in range(1, 14)}
    for item in evidence["artifacts"]:
        assert sha256_file(sample_run.out_dir / item["name"]) == item["sha256"]
    assert registry.validate(parse_ref("evidence@1.0.0"), evidence) == []


def test_every_rule_in_the_pack_has_exactly_one_check(sample_run, rule_pack):
    rule_checks = [item for item in sample_run.evidence["checks"] if item["kind"] == "rule"]
    assert sorted(item["id"] for item in rule_checks) == sorted(rule.id for rule in rule_pack.rules)
    disabled = checks_by_id(sample_run.evidence)["SIDE_PANEL_MIN_THICKNESS"]
    assert disabled["status"] == "SKIPPED" and disabled["severity"] == "warning"


# ---- 时效性 -----------------------------------------------------------------


@pytest.fixture
def copy_of_sample_output(sample_run, tmp_path) -> Path:
    target = tmp_path / "copy"
    shutil.copytree(sample_run.out_dir, target)
    return target


def test_verify_passes_on_untouched_output(registry, copy_of_sample_output, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # 证据里的相对路径按平台根目录还原，与当前目录无关
    report = verify_output(copy_of_sample_output, registry)
    assert report.status == PASS
    assert report.freshness == "FRESH"
    assert report.problems == ()


def test_verify_detects_artifact_tampering(registry, copy_of_sample_output):
    with (copy_of_sample_output / "quote.md").open("a", encoding="utf-8") as handle:
        handle.write("\n手工改了一行\n")
    report = verify_output(copy_of_sample_output, registry)
    assert report.status == STALE
    assert any("quote.md" in problem for problem in report.problems)


def test_verify_detects_missing_artifact(registry, copy_of_sample_output):
    (copy_of_sample_output / "nesting.svg").unlink()
    report = verify_output(copy_of_sample_output, registry)
    assert report.status == STALE
    assert any("产物缺失" in problem for problem in report.problems)


def test_verify_detects_input_change(registry, copy_of_sample_output, tmp_path):
    changed = tmp_path / "changed.json"
    changed.write_text(SAMPLE_PATH.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert verify_output(copy_of_sample_output, registry, input_path=changed).status == STALE


def test_verify_detects_rule_pack_change(registry, copy_of_sample_output, vertical, tmp_path):
    changed = tmp_path / "pack.yaml"
    changed.write_text(vertical.default_rule_pack.read_text(encoding="utf-8") + "\n# 改了一个注释\n", encoding="utf-8")
    assert verify_output(copy_of_sample_output, registry, rule_pack_path=changed).status == STALE


def test_verify_detects_code_change(registry, copy_of_sample_output, sample_run, tmp_path):
    code = sample_run.evidence["code"]
    assert verify_output(copy_of_sample_output, registry, code={**code, "source_sha256": "0" * 64}).status == STALE

    # commit 变化：证据记录的是 a，当前是 b（直接改写证据副本，不依赖仓库是否已有提交）
    (copy_of_sample_output / "manifest.json").unlink()
    (copy_of_sample_output / "delivery.zip").unlink()
    recorded = {**sample_run.evidence, "code": {**code, "commit": "a" * 40}}
    (copy_of_sample_output / "evidence.json").write_text(json.dumps(recorded, ensure_ascii=False), encoding="utf-8")
    assert verify_output(copy_of_sample_output, registry, code={**code, "commit": "b" * 40}).status == STALE
    assert verify_output(copy_of_sample_output, registry, code={**code, "commit": "a" * 40}).status == PASS


def test_unverifiable_input_is_not_reported_as_pass(registry, copy_of_sample_output, tmp_path):
    report = verify_output(copy_of_sample_output, registry, input_path=tmp_path / "missing.json")
    assert report.freshness == "UNKNOWN"
    assert report.status == NOT_VERIFIED


def test_missing_or_broken_evidence_is_invalid(registry, copy_of_sample_output):
    assert verify_output(copy_of_sample_output.parent / "nowhere", registry).status == "NOT_FOUND"
    (copy_of_sample_output / "evidence.json").write_text("{not json", encoding="utf-8")
    assert verify_output(copy_of_sample_output, registry).status == "INVALID"
    (copy_of_sample_output / "evidence.json").write_text(json.dumps({"contract": "evidence@9.9.9"}), encoding="utf-8")
    assert verify_output(copy_of_sample_output, registry).status == "INVALID"


def test_manifest_mismatch_is_not_reported_as_pass(registry, copy_of_sample_output):
    manifest_path = copy_of_sample_output / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["items"][0]["sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    report = verify_output(copy_of_sample_output, registry)
    assert report.status == NOT_VERIFIED
    assert any("manifest.json" in problem for problem in report.problems)


def test_freshness_dimensions_are_reported(registry, copy_of_sample_output, sample_run):
    report = check_freshness(sample_run.evidence, base_dir=copy_of_sample_output)
    assert [dimension.name for dimension in report.dimensions] == ["artifacts", "input", "rule_pack", "code"]
    assert all(dimension.status == "OK" for dimension in report.dimensions)


# ---- 旧证据标 STALE ---------------------------------------------------------


def test_rerun_marks_previous_evidence_stale(vertical, tmp_path):
    out_dir = tmp_path / "out"
    first = run_vertical(vertical, SAMPLE_PATH, out_dir, now=MOMENT, run_id="run-1")
    assert first.packaged and first.stale_evidence_path is None

    second = run_vertical(vertical, SAMPLE_PATH, out_dir, now=MOMENT, run_id="run-2")
    stale_path = out_dir / "evidence.stale.json"
    assert second.stale_evidence_path == stale_path
    stale = json.loads(stale_path.read_text(encoding="utf-8"))
    assert stale["run_id"] == "run-1"
    assert stale["freshness"] == STALE
    assert stale["stale"] == {"reason": "superseded", "since": "2026-01-02T03:04:05Z", "superseded_by": "run-2"}
    assert Evidence.from_dict(stale).effective_status == STALE  # 旧判定是 PASS，但对外状态是 STALE
    current = json.loads((out_dir / "evidence.json").read_text(encoding="utf-8"))
    assert current["run_id"] == "run-2" and current["freshness"] == "FRESH"
    assert len(list(out_dir.glob("evidence*.json"))) == 2


def test_failed_rerun_withdraws_previous_delivery(vertical, registry, tmp_path):
    out_dir = tmp_path / "out"
    assert run_vertical(vertical, SAMPLE_PATH, out_dir, run_id="run-1").packaged
    assert (out_dir / "delivery.zip").exists()

    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps({"contract": "design.furniture@1.0.0", "vertical": "furniture"}), encoding="utf-8")
    second = run_vertical(vertical, broken, out_dir, run_id="run-2")

    assert second.verdict == FAIL
    assert not (out_dir / "delivery.zip").exists()
    assert not (out_dir / "manifest.json").exists()
    assert not (out_dir / "cutlist.csv").exists()  # 上一轮的产物已撤下，不会与本轮证据混在一起
    assert (out_dir / "evidence.stale.json").exists()
    current = json.loads((out_dir / "evidence.json").read_text(encoding="utf-8"))
    assert current["delivery"] == {"status": "BLOCKED", "reason": "判定为 FAIL，未生成交付包"}
    assert checks_by_id(current)["contract:design.furniture@1.0.0"]["status"] == FAIL
    assert verify_output(out_dir, registry).status == FAIL


def test_interrupted_run_leaves_no_current_evidence(vertical, registry, tmp_path):
    out_dir = tmp_path / "out"
    run_vertical(vertical, SAMPLE_PATH, out_dir, run_id="run-1")
    supersede_previous(out_dir, "run-2", "2026-01-02T03:04:05Z")  # 新一轮运行开始后中途崩溃
    assert not (out_dir / "evidence.json").exists()
    assert not (out_dir / "delivery.zip").exists()
    assert not (out_dir / "quote.json").exists()
    assert verify_output(out_dir, registry).status == "NOT_FOUND"
    assert json.loads((out_dir / "evidence.stale.json").read_text(encoding="utf-8"))["freshness"] == STALE


def test_unverifiable_design_is_not_reported_as_passed(run_design):
    design = make_design()
    del design["materials"][1]["density_kg_m3"]  # 门板用的木纹板没有密度
    result = run_design(design)
    assert checks_by_id(result.evidence)["DOOR_MAX_WEIGHT"]["status"] == NOT_VERIFIED
    # 该规则是 warning 级，不阻断交付；但证据里它不是 PASS
    assert result.verdict == PASS


def test_unknown_input_field_fails_the_contract(run_design):
    design = make_design()
    design["cabinets"][0]["surprise"] = 1
    result = run_design(design)
    assert checks_by_id(result.evidence)["contract:design.furniture@1.0.0"]["status"] == FAIL
    assert result.verdict == FAIL
    assert not (result.out_dir / "cutlist.csv").exists()
    assert (result.out_dir / "report.html").exists()
