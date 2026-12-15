"""光伏支架垂直：几何与力学、14 条规则、报价、排版、DXF、切割清单、Word 与生成器。"""

from __future__ import annotations

import copy
import csv
import io
import json
from functools import lru_cache
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.hashing import sha256_bytes
from core.pipeline import run_vertical
from core.rules import RuleContext, RuleEngine, load_rule_pack
from verticals.solarmount import get_vertical
from verticals.solarmount.generator import CATEGORIES, design_passes, generate_specs, summarize_design
from verticals.solarmount.model import (
    BUCKLING_PHI,
    CONCRETE_DENSITY_KN_M3,
    KIND_MODULUS,
    KIND_STRENGTH,
    LoadCase,
    section_of,
)
from verticals.solarmount.process import SolarMountProcessEngine
from verticals.solarmount.rules import RULE_EVALUATORS
from verticals.solarmount.vertical import CUTLIST_CONTRACT

SAMPLE = Path(__file__).parents[1] / "verticals" / "solarmount" / "samples" / "ground-mount.json"
SEED = 20261223


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _specs() -> dict[str, dict]:
    return dict(generate_specs(10, SEED))


def _spec(key: str) -> dict:
    return copy.deepcopy(_specs()[f"solarmount-{key}-001.json"])


@lru_cache(maxsize=1)
def _pack():
    vertical = get_vertical()
    registry = ContractRegistry.with_core_contracts()
    registry.add_directory(vertical.contract_directory)
    return load_rule_pack(vertical.default_rule_pack, registry)


def _items(design: dict):
    return SolarMountProcessEngine().process(design)


def _rule_fails(design: dict) -> set[str]:
    items = _items(design)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_pack(), RuleContext(design=design, data={"items": items}))
    return {check.id for check in checks if check.status == "FAIL"}


def _registry() -> ContractRegistry:
    registry = ContractRegistry.with_core_contracts()
    registry.add_directory(get_vertical().contract_directory)
    return registry


@pytest.fixture(scope="module")
def sample_out(tmp_path_factory):
    out = tmp_path_factory.mktemp("solarmount")
    path = out / "design.json"
    path.write_text(json.dumps(_sample(), ensure_ascii=False), encoding="utf-8")
    result = run_vertical(get_vertical(), path, out / "out")
    return result, out / "out"


# ---------------------------------------------------------------- 契约与流水线
def test_sample_matches_input_contract() -> None:
    registry = _registry()
    vertical = get_vertical()
    assert registry.validate(parse_ref(vertical.input_contract), _sample()) == []


def test_cutlist_contract_matches_item_dict() -> None:
    design = _sample()
    items = _items(design)
    payload = {"contract": CUTLIST_CONTRACT, "items": [item.to_dict() for item in items]}
    assert _registry().validate(parse_ref(CUTLIST_CONTRACT), payload) == []
    roof = next(item for item in items if item.category == "roof_mount")
    assert "foundation" not in roof.to_dict()


def test_pipeline_passes_and_writes_artifacts(sample_out) -> None:
    result, out = sample_out
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf", "P2.dxf", "P3.dxf"):
        assert (out / name).is_file(), name
    for name in ("nesting.json", "quote.json"):
        ref = "nesting.solarmount@1.0.0" if name.startswith("nesting") else "quote.solarmount@1.0.0"
        assert _registry().validate(parse_ref(ref), json.loads((out / name).read_text(encoding="utf-8"))) == []


def test_all_fourteen_rules_are_evaluated(sample_out) -> None:
    result, _ = sample_out
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert evaluated == set(RULE_EVALUATORS)
    assert len(evaluated) == 14


# ---------------------------------------------------------------- 几何与力学
def test_parts_composition_and_brace_length() -> None:
    item = _items(_sample())[0]
    assert item.category == "ground_mount"
    roles = [part.role for part in item.parts]
    assert roles == ["立柱", "横梁", "斜撑", "连接板", "底板"]
    assert item.post_count == 2 * (item.rows + 1)
    assert item.beam_count == item.rows + 1
    brace = item.part("brace")
    assert brace.length == pytest.approx(item.height / 0.70710678, rel=1e-4)
    assert item.plate_area_m2 == pytest.approx(sum(part.area_m2 * part.quantity for part in item.plate_parts))


def test_beam_load_moment_and_stress_formula() -> None:
    item = _items(_sample())[0]
    q = item.loads.control_kpa * item.beam_spacing / 1000.0
    assert item.beam_line_load == pytest.approx(q)
    moment = q * (item.span / 1000.0) ** 2 / 8.0
    assert item.beam_moment == pytest.approx(moment)
    assert item.beam_stress == pytest.approx(moment * 1_000_000.0 / item.beam_section.modulus_mm3)


def test_beam_deflection_formula() -> None:
    item = _items(_sample())[0]
    q = item.beam_line_load
    section = item.beam_section
    expected = 5.0 * q * item.span**4 / (384.0 * KIND_MODULUS[item.material.kind] * section.inertia_mm4)
    assert item.beam_deflection == pytest.approx(expected)
    assert item.beam_deflection < item.span / item.deflection_limit


def test_post_axial_and_buckling_formula() -> None:
    item = _items(_sample())[0]
    q = item.beam_line_load
    reactions = item.beam_count * q * (item.span / 1000.0) / 2.0
    self_weight = (item.profile_weight_kg + item.plate_weight_kg) * 0.00981
    assert item.post_axial == pytest.approx(reactions + self_weight)
    assert item.post_stress == pytest.approx(item.post_axial * 1000.0 / (BUCKLING_PHI * item.post_section.area_mm2))


def test_weight_and_galvanized_area_formula() -> None:
    item = _items(_sample())[0]
    plate = sum(part.area_m2 * (part.thickness / 1000.0) * part.density * part.quantity for part in item.plate_parts)
    profile = sum(part.section_area_mm2 * part.length * part.density / 1e9 * part.quantity for part in item.profile_parts)
    assert item.plate_weight_kg == pytest.approx(plate, rel=1e-9)
    assert item.profile_weight_kg == pytest.approx(profile, rel=1e-9)
    assert item.weight_kg == pytest.approx(plate + profile)
    galvanized = sum(part.surface_m2 * part.quantity for part in item.parts if part.is_steel)
    assert item.galvanized_area_m2 == pytest.approx(galvanized)
    section = section_of(item.sections["beam"])
    assert section.modulus_mm3 == pytest.approx(section.inertia_mm4 / (section.height / 2.0))


def test_foundation_volume_and_required_volume() -> None:
    item = _items(_sample())[0]
    foundation = item.foundation
    assert foundation.volume_m3 == pytest.approx(foundation.length * foundation.width * foundation.depth / 1e9)
    tributary = (item.span / 1000.0) * (item.beam_spacing / 1000.0)
    moment = item.loads.wind_kpa * tributary * (item.height / 1000.0)
    lever = foundation.length / 1000.0 / 2.0
    expected = max(moment / lever / CONCRETE_DENSITY_KN_M3, foundation.footprint_m2 * 0.8)
    assert item.overturning_moment == pytest.approx(moment)
    assert item.required_foundation_volume == pytest.approx(expected)
    assert foundation.volume_m3 >= item.required_foundation_volume


def test_wind_and_snow_load_formula() -> None:
    design = _sample()
    site = design["site"]
    loads = _items(design)[0].loads
    assert isinstance(loads, LoadCase)
    assert loads.wind_kpa == pytest.approx(1.6 * 1.3 * site["height_coefficient"] * site["basic_wind_pressure_kpa"])
    assert loads.snow_load_kpa == pytest.approx(site["snow_factor"] * site["snow_load_kpa"])
    assert loads.control_kpa == pytest.approx(max(loads.wind_kpa, loads.snow_load_kpa))


# ---------------------------------------------------------------- 14 条规则逐个 FAIL
def test_wind_load_rule_fails() -> None:
    design = _spec("ground_mount")
    design["site"]["basic_wind_pressure_kpa"] = 1.8
    assert "WIND_LOAD" in _rule_fails(design)


def test_snow_load_rule_fails() -> None:
    design = _spec("ground_mount")
    design["site"]["snow_load_kpa"] = 2.5
    assert "SNOW_LOAD" in _rule_fails(design)


def test_beam_stress_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["span_mm"] = 9000.0
    design["items"][0]["sections"]["beam"] = "C80x40x15x2.5"
    assert "BEAM_STRESS" in _rule_fails(design)


def test_beam_deflection_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["span_mm"] = 9000.0
    design["items"][0]["sections"]["beam"] = "C160x60x20x4.0"
    design["materials"][0]["kind"] = "Q355"
    assert "BEAM_DEFLECTION" in _rule_fails(design)


def test_post_buckling_rule_fails() -> None:
    design = _spec("ground_mount")
    item = design["items"][0]
    item["sections"]["post"] = "SHS60x40x2.5"
    item["beam_spacing_mm"] = 6000.0
    item["rows"] = 6
    design["site"]["basic_wind_pressure_kpa"] = 0.9
    design["site"]["height_coefficient"] = 1.8
    assert "POST_BUCKLING" in _rule_fails(design)


def test_galvanizing_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["zinc_um"] = 40.0
    assert "GALVANIZING" in _rule_fails(design)
    design["site"]["exposure"] = "C4"
    design["items"][0]["zinc_um"] = 70.0
    assert "GALVANIZING" in _rule_fails(design)


def test_connector_spec_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["bolt_diameter_mm"] = 8.0
    assert "CONNECTOR_SPEC" in _rule_fails(design)
    design = _spec("ground_mount")
    design["items"][0]["hole_edge_mm"] = 10.0
    assert "CONNECTOR_SPEC" in _rule_fails(design)


def test_foundation_size_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["foundation"]["depth_mm"] = 500.0
    assert "FOUNDATION_SIZE" in _rule_fails(design)


def test_drainage_spacing_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["row_spacing_mm"] = 1000.0
    assert "DRAINAGE_SPACING" in _rule_fails(design)


def test_base_spacing_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["foundation_spacing_mm"] = 3500.0
    assert "BASE_SPACING" in _rule_fails(design)


def test_steel_thickness_rule_fails() -> None:
    design = _spec("ground_mount")
    design["materials"][0]["thickness"] = 1.5
    assert "STEEL_THICKNESS" in _rule_fails(design)


def test_aluminum_thickness_rule_fails() -> None:
    design = _spec("roof_mount")
    design["materials"][0].update({"kind": "6063", "thickness": 4.0, "finish": "anodized", "density_kg_m3": 2700.0})
    design["items"][0]["sections"] = {"post": "AL60x40x2.0", "beam": "AL80x40x2.5", "brace": "AL60x40x2.0"}
    assert "ALUMINUM_THICKNESS" in _rule_fails(design)


def test_sheet_fit_rule_fails() -> None:
    design = _spec("ground_mount")
    design["items"][0]["hole_pitch_mm"] = 3000.0
    assert "SHEET_FIT" in _rule_fails(design)


def test_sheet_spacing_range_rule_fails() -> None:
    design = _spec("ground_mount")
    design["process"]["sheet_spacing_mm"] = 1.0
    assert "SHEET_SPACING_RANGE" in _rule_fails(design)


# ---------------------------------------------------------------- 报价、排版、DXF、清单、Word
def test_quote_conservation_and_lines(sample_out) -> None:
    _, out = sample_out
    quote = json.loads((out / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"STEEL", "ALUMINUM", "GALVANIZE", "CONNECTOR", "CONCRETE", "CUT", "PUNCH", "ASSEMBLY"} <= ids
    assert quote["process_hours"]["total"] == pytest.approx(sum(value for key, value in quote["process_hours"].items() if key != "total"), abs=1e-3)
    items = _items(_sample())
    steel = sum(item.steel_weight_kg * item.quantity for item in items)
    aluminum = sum(item.aluminum_weight_kg * item.quantity for item in items)
    steel_line = next(line for line in quote["lines"] if line["id"] == "STEEL")
    aluminum_line = next(line for line in quote["lines"] if line["id"] == "ALUMINUM")
    assert steel_line["quantity"] == pytest.approx(steel, abs=0.01)
    assert aluminum_line["quantity"] == pytest.approx(aluminum, abs=0.01)
    assert aluminum > 0 and steel > 0


def test_nesting_keeps_spacing(sample_out) -> None:
    _, out = sample_out
    nesting = json.loads((out / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    assert nesting["unplaced"] == []
    for sheet in nesting["sheets"]:
        placements = sheet["placements"]
        for index, first in enumerate(placements):
            for second in placements[index + 1 :]:
                dx = max(first["x_mm"] - (second["x_mm"] + second["length_mm"]), second["x_mm"] - (first["x_mm"] + first["length_mm"]), 0.0)
                dy = max(first["y_mm"] - (second["y_mm"] + second["width_mm"]), second["y_mm"] - (first["y_mm"] + first["width_mm"]), 0.0)
                assert max(dx, dy) >= spacing - 1e-6


def test_dxf_layers_and_entities(sample_out) -> None:
    _, out = sample_out
    item = _items(_sample())[0]
    document = ezdxf.readfile(str(out / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types
    assert len(list(document.modelspace().query('POLYLINE[layer=="CUT"]'))) == len(item.plate_parts)
    assert len(list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))) == sum(len(part.holes) for part in item.plate_parts)


def test_cutlist_csv_has_profile_and_connector_rows(sample_out) -> None:
    _, out = sample_out
    text = (out / "cutlist.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) > 5
    types = {row["类型"] for row in rows}
    assert {"型材", "钢板", "连接件"} <= types
    profiles = [row for row in rows if row["类型"] == "型材"]
    assert any(row["规格"].startswith("C120x60x20x3.0") for row in profiles)
    assert any(row["用途"] == "立柱" and float(row["长度(mm)"]) == 2200.0 for row in profiles)
    connector = next(row for row in rows if row["类型"] == "连接件")
    assert connector["规格"].startswith("M")
    plates = [row for row in rows if row["类型"] == "钢板"]
    assert any(row["用途"] == "连接板" and float(row["板厚(mm)"]) == 4.0 for row in plates)


def test_word_document_has_structure_section_and_images(sample_out) -> None:
    _, out = sample_out
    document = WordDocument(str(out / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    for title in ("产品概览", "结构示意", "单件清单（BOM）", "结构校核", "排版图", "成本拆分", "DXF 文件清单"):
        assert title in headings
    assert len(document.tables) >= 6
    assert len([rel for rel in document.part.rels.values() if "image" in rel.reltype]) >= 4


def test_evidence_records_docx_sha(sample_out) -> None:
    result, out = sample_out
    artifacts = {artifact["name"]: artifact for artifact in result.evidence["artifacts"]}
    assert artifacts["product.docx"]["sha256"] == sha256_bytes((out / "product.docx").read_bytes())


# ---------------------------------------------------------------- 生成器
def test_generate_specs_cover_categories_and_pass() -> None:
    specs = generate_specs(50, SEED)
    assert len(specs) == 50
    counts: dict[str, int] = {}
    for _, design in specs:
        ok, reason = design_passes(design)
        assert ok, reason
        key = design["items"][0]["category"]
        counts[key] = counts.get(key, 0) + 1
    assert len(counts) == len(CATEGORIES)
    assert set(counts.values()) == {5}


def test_generate_specs_are_byte_identical() -> None:
    first = generate_specs(10, SEED)
    second = generate_specs(10, SEED)
    assert [name for name, _ in first] == [name for name, _ in second]
    assert [json.dumps(design, sort_keys=True, ensure_ascii=False) for _, design in first] == [
        json.dumps(design, sort_keys=True, ensure_ascii=False) for _, design in second
    ]


def test_summarize_design_returns_chinese_category_and_size() -> None:
    design = _spec("carport")
    summary = summarize_design(design, "solarmount-carport-001.json")
    assert summary["category"] == "车棚"
    assert summary["size"] == f"{design['items'][0]['span_mm']:g}×{design['items'][0]['height_mm']:g}"


def test_strength_table_matches_standard() -> None:
    assert KIND_STRENGTH["Q235"] == 215.0
    assert KIND_STRENGTH["Q355"] == 305.0
    assert KIND_STRENGTH["6063"] == 90.0
    assert KIND_MODULUS["6063"] == 70000.0
