"""语义契约：Schema 有效性、版本引用与校验。"""

from __future__ import annotations

import copy

import pytest
from jsonschema import Draft202012Validator

from core.contracts import ContractRef, ContractRegistry, parse_ref

DESIGN = "design.furniture@1.0.0"


def test_all_expected_contracts_are_registered(registry: ContractRegistry):
    names = {str(ref) for ref in registry.contracts()}
    assert names == {
        "evidence@1.0.0",
        "rulepack@1.0.0",
        "manifest@1.0.0",
        "design.furniture@1.0.0",
        "cutlist.furniture@1.0.0",
        "nesting.furniture@1.0.0",
        "quote.furniture@1.0.0",
    }


def test_registered_schemas_are_valid(registry: ContractRegistry):
    for ref in registry.contracts():
        Draft202012Validator.check_schema(registry.schema(ref))


def test_parse_ref_requires_name_and_semver():
    assert parse_ref("design.furniture@1.0.0") == ContractRef("design.furniture", "1.0.0")
    for bad in ("design.furniture", "design.furniture@1.0", "Design@1.0.0", "@1.0.0"):
        with pytest.raises(ValueError):
            parse_ref(bad)


def test_registry_reports_latest_version_and_unknown_contracts(registry: ContractRegistry):
    assert registry.latest("evidence") == ContractRef("evidence", "1.0.0")
    assert registry.latest("does-not-exist") is None
    with pytest.raises(KeyError):
        registry.schema(parse_ref("does-not-exist@1.0.0"))


def test_sample_design_conforms(registry: ContractRegistry, sample_design):
    assert registry.validate(parse_ref(DESIGN), sample_design) == []


def test_unknown_property_is_rejected(registry: ContractRegistry, sample_design):
    design = copy.deepcopy(sample_design)
    design["cabinets"][0]["color"] = "red"
    issues = registry.validate(parse_ref(DESIGN), design)
    assert any(issue.path == "$.cabinets[0]" for issue in issues)


def test_missing_required_field_reports_its_location(registry: ContractRegistry, sample_design):
    design = copy.deepcopy(sample_design)
    del design["cabinets"][0]["width"]
    issues = registry.validate(parse_ref(DESIGN), design)
    assert any(issue.path == "$.cabinets[0]" and "width" in issue.message for issue in issues)


def test_contract_version_is_part_of_the_contract(registry: ContractRegistry, sample_design):
    design = copy.deepcopy(sample_design)
    design["contract"] = "design.furniture@2.0.0"
    assert registry.validate(parse_ref(DESIGN), design) != []


def test_evidence_contract_rejects_pass_with_blocked_delivery(registry: ContractRegistry, sample_run):
    evidence = copy.deepcopy(sample_run.evidence)
    evidence["delivery"] = {"status": "BLOCKED", "reason": "手动改坏"}
    assert registry.validate(parse_ref("evidence@1.0.0"), evidence) != []


def test_evidence_contract_rejects_stale_without_reason(registry: ContractRegistry, sample_run):
    evidence = copy.deepcopy(sample_run.evidence)
    evidence["freshness"] = "STALE"
    assert registry.validate(parse_ref("evidence@1.0.0"), evidence) != []


def test_manifest_contract_only_allows_pass(registry: ContractRegistry):
    manifest = {
        "contract": "manifest@1.0.0",
        "run_id": "r1",
        "created_at": "2026-01-01T00:00:00Z",
        "vertical": {"name": "furniture", "version": "1.0.0"},
        "verdict": "FAIL",
        "evidence": {"path": "evidence.json", "sha256": "0" * 64, "bytes": 1},
        "items": [{"path": "a.csv", "role": "cutlist", "media_type": "text/csv", "sha256": "0" * 64, "bytes": 1}],
        "package": "delivery.zip",
    }
    assert registry.validate(parse_ref("manifest@1.0.0"), manifest) != []
    manifest["verdict"] = "PASS"
    assert registry.validate(parse_ref("manifest@1.0.0"), manifest) == []
