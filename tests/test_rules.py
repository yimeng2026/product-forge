"""规则包与规则引擎：加载、启停、阈值、严重度与 NOT_VERIFIED 语义。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from core.contracts import ContractRegistry
from core.evidence import FAIL, NOT_VERIFIED, PASS, SKIPPED
from core.pipeline import run_vertical
from core.rules import Rule, RuleContext, RuleEngine, RuleOutcome, RulePack, RulePackError, load_rule_pack
from verticals.furniture.vertical import FurnitureVertical

from conftest import checks_by_id


def raw_pack(vertical: FurnitureVertical) -> dict[str, Any]:
    return yaml.safe_load(vertical.default_rule_pack.read_text(encoding="utf-8"))


def write_pack(data: dict[str, Any], path: Path) -> Path:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def rule(data: dict[str, Any], rule_id: str) -> dict[str, Any]:
    return next(item for item in data["rules"] if item["id"] == rule_id)


def test_default_pack_metadata(rule_pack: RulePack):
    assert (rule_pack.id, rule_pack.version, rule_pack.vertical) == ("furniture-dfm", "1.0.0", "furniture")
    assert len(rule_pack.rules) == 16
    assert (rule_pack.enabled_count, rule_pack.disabled_count) == (15, 1)
    assert len(rule_pack.sha256) == 64
    assert rule_pack.path == "verticals/furniture/rules/furniture-dfm.yaml"
    for item in rule_pack.rules:
        assert item.explain and item.severity in ("error", "warning", "info")
        assert item.threshold is not None


def test_yaml_threshold_keys_are_normalized_to_strings(rule_pack: RulePack):
    assert rule_pack.get("DOOR_HINGE_COUNT").threshold == {"1000": 2, "1600": 3, "2000": 4, "2400": 5, "default": 6}


def test_json_pack_is_equivalent(vertical: FurnitureVertical, registry: ContractRegistry, rule_pack: RulePack, tmp_path):
    path = tmp_path / "pack.json"
    path.write_text(json.dumps(raw_pack(vertical), ensure_ascii=False), encoding="utf-8")
    loaded = load_rule_pack(path, registry)
    assert [(item.id, item.threshold, item.enabled, item.severity) for item in loaded.rules] == [
        (item.id, item.threshold, item.enabled, item.severity) for item in rule_pack.rules
    ]
    assert loaded.sha256 != rule_pack.sha256  # 摘要跟文件内容走，不跟格式走


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: rule(data, "ROOM_FIT").pop("explain"),
        lambda data: rule(data, "ROOM_FIT").update(severity="fatal"),
        lambda data: data.update(contract="rulepack@9.9.9"),
        lambda data: data["rules"].append(dict(rule(data, "ROOM_FIT"))),
        lambda data: data.update(rules=[]),
    ],
    ids=["missing-explain", "bad-severity", "wrong-contract", "duplicate-id", "empty-rules"],
)
def test_invalid_packs_are_rejected(vertical: FurnitureVertical, registry: ContractRegistry, tmp_path, mutate):
    data = raw_pack(vertical)
    mutate(data)
    with pytest.raises(RulePackError):
        load_rule_pack(write_pack(data, tmp_path / "bad.yaml"), registry)


def test_unknown_file_type_is_rejected(registry: ContractRegistry, tmp_path):
    path = tmp_path / "pack.txt"
    path.write_text("contract: rulepack@1.0.0", encoding="utf-8")
    with pytest.raises(RulePackError):
        load_rule_pack(path, registry)


def test_disabled_rule_is_skipped_not_passed(vertical: FurnitureVertical, run_design, sample_design, tmp_path):
    data = raw_pack(vertical)
    rule(data, "PANEL_MAX_LENGTH")["enabled"] = False
    result = run_design(sample_design, rule_pack_path=write_pack(data, tmp_path / "pack.yaml"))
    check = checks_by_id(result.evidence)["PANEL_MAX_LENGTH"]
    assert check["status"] == SKIPPED
    assert result.verdict == PASS
    assert result.packaged


def test_unknown_rule_is_not_verified_and_blocks_delivery(vertical: FurnitureVertical, run_design, sample_design, tmp_path):
    data = raw_pack(vertical)
    data["rules"].append(
        {
            "id": "CNC_TOLERANCE",
            "title": "CNC 加工公差",
            "severity": "error",
            "enabled": True,
            "threshold": 0.1,
            "explain": "当前垂直尚未实现该规则的评估器，用来验证 NOT_VERIFIED 语义。",
        }
    )
    result = run_design(sample_design, rule_pack_path=write_pack(data, tmp_path / "pack.yaml"))
    check = checks_by_id(result.evidence)["CNC_TOLERANCE"]
    assert check["status"] == NOT_VERIFIED
    assert result.verdict == NOT_VERIFIED
    assert not result.packaged
    assert not (result.out_dir / "delivery.zip").exists()


def test_threshold_change_flips_the_result(vertical: FurnitureVertical, run_design, sample_design, tmp_path):
    data = raw_pack(vertical)
    rule(data, "PANEL_MAX_LENGTH")["threshold"] = 2000
    result = run_design(sample_design, rule_pack_path=write_pack(data, tmp_path / "pack.yaml"))
    check = checks_by_id(result.evidence)["PANEL_MAX_LENGTH"]
    assert check["status"] == FAIL
    assert check["threshold"] == 2000
    assert check["measured"]["max_long_side_mm"] == 2400
    assert result.verdict == FAIL
    assert not result.packaged


def test_severity_decides_whether_a_failure_blocks(vertical: FurnitureVertical, run_design, sample_design, tmp_path):
    data = raw_pack(vertical)
    shelf = rule(data, "SHELF_MAX_SPAN")
    shelf["threshold"] = 100

    shelf["severity"] = "warning"
    warning = run_design(sample_design, rule_pack_path=write_pack(data, tmp_path / "warning.yaml"), name="a.json")
    assert checks_by_id(warning.evidence)["SHELF_MAX_SPAN"]["status"] == FAIL
    assert warning.verdict == PASS
    assert warning.packaged

    shelf["severity"] = "error"
    error = run_design(sample_design, rule_pack_path=write_pack(data, tmp_path / "error.yaml"), name="b.json")
    assert checks_by_id(error.evidence)["SHELF_MAX_SPAN"]["status"] == FAIL
    assert error.verdict == FAIL
    assert not error.packaged


def test_rule_pack_of_another_vertical_is_refused(vertical: FurnitureVertical, sample_design, tmp_path):
    data = raw_pack(vertical)
    data["vertical"] = "sheet-metal"
    input_path = tmp_path / "design.json"
    input_path.write_text(json.dumps(sample_design), encoding="utf-8")
    with pytest.raises(Exception, match="sheet-metal"):
        run_vertical(vertical, input_path, tmp_path / "out", rule_pack_path=write_pack(data, tmp_path / "pack.yaml"))


def _single_rule_pack(threshold: Any = 1) -> RulePack:
    item = Rule(id="X", title="测试规则", severity="error", enabled=True, threshold=threshold, explain="用于引擎单元测试的规则。")
    return RulePack(id="t", version="1.0.0", vertical="furniture", title="t", description="", rules=(item,), path=None, sha256="0" * 64)


def test_evaluator_exception_is_not_verified():
    def boom(rule: Rule, ctx: RuleContext) -> RuleOutcome:
        raise RuntimeError("评估器坏了")

    (check,) = RuleEngine({"X": boom}).evaluate(_single_rule_pack(), RuleContext(design={}, data={}))
    assert check.status == NOT_VERIFIED
    assert "评估器坏了" in check.message


def test_missing_stage_data_is_not_verified():
    def needs_nesting(rule: Rule, ctx: RuleContext) -> RuleOutcome:
        ctx.require("nesting")
        return RuleOutcome(PASS, "不会走到这里")

    (check,) = RuleEngine({"X": needs_nesting}).evaluate(_single_rule_pack(), RuleContext(design={}, data={}))
    assert check.status == NOT_VERIFIED
    assert "nesting" in check.message


def test_illegal_evaluator_status_is_not_verified():
    def bogus(rule: Rule, ctx: RuleContext) -> RuleOutcome:
        return RuleOutcome("OK", "看起来通过了")

    (check,) = RuleEngine({"X": bogus}).evaluate(_single_rule_pack(), RuleContext(design={}, data={}))
    assert check.status == NOT_VERIFIED


def test_engine_attaches_rule_metadata():
    def fine(rule: Rule, ctx: RuleContext) -> RuleOutcome:
        return RuleOutcome(PASS, "通过", measured={"value": 1})

    (check,) = RuleEngine({"X": fine}).evaluate(_single_rule_pack(threshold=5), RuleContext(design={}, data={}))
    assert (check.id, check.kind, check.severity, check.threshold, check.source) == ("X", "rule", "error", 5, "t@1.0.0")
    assert check.measured == {"value": 1}
