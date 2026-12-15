"""酒店家具垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.hospitalityfurniture import get_vertical
from verticals.hospitalityfurniture.generator import CATEGORIES, design_passes, generate_specs
from verticals.hospitalityfurniture.model import GRAVITY, STAINLESS_MODULUS
from verticals.hospitalityfurniture.process import HospitalityFurnitureProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "hospitalityfurniture" / "samples" / "guest-room-suite.json"
SEED = 20261222
ENGINE = HospitalityFurnitureProcessEngine()


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"hospitalityfurniture-{key}-001.json"]


def _run(tmp_path: Path, design: dict):
    path = tmp_path / "design.json"
    path.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_vertical(get_vertical(), path, tmp_path / "out")


def _failed_ids(result) -> set[str]:
    return {check["id"] for check in result.evidence["checks"] if check["status"] == "FAIL"}


@pytest.fixture()
def design() -> dict:
    return _sample()


def test_sample_matches_input_contract(design: dict) -> None:
    registry = ContractRegistry.with_core_contracts()
    vertical = get_vertical()
    registry.add_directory(vertical.contract_directory)
    assert registry.validate(parse_ref(vertical.input_contract), design) == []


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in (
        "cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md",
        "product.docx", "report.html", "P1.dxf", "P2.dxf", "P3.dxf",
    ):
        assert (tmp_path / "out" / name).is_file()


def test_cabinet_parts_and_material_split() -> None:
    item = ENGINE.process(_spec("wardrobe"))[0]
    assert item.structure == "cabinet"
    roles = [part.role for part in item.parts]
    assert roles[:6] == ["顶板", "底板", "左侧板", "右侧板", "背板", "踢脚板"]
    assert sum(1 for part in item.parts if part.key.startswith("door")) == item.door_count
    assert item.flat_area_m2 == pytest.approx(sum(part.area_m2 for part in item.parts))
    board = sum(part.area_m2 for part in item.parts if item.materials[part.material_id].is_board)
    assert item.board_area_m2 == pytest.approx(board)
    assert item.solid_surface_area_m2 == pytest.approx(0.0)
    assert item.weight_kg == pytest.approx(item.panel_weight_kg + item.veneer_weight_kg + item.glass_weight_kg)


def test_veneer_area_is_sum_of_declared_faces() -> None:
    item = ENGINE.process(_spec("wardrobe"))[0]
    expected = sum(part.area_m2 * part.veneer_faces for part in item.parts)
    assert item.veneer_area_m2 == pytest.approx(expected)
    assert item.veneer_faces == 2
    assert all(part.veneer_faces == 2 for part in item.parts if part.key.startswith("door"))
    assert item.veneer_area_m2 / item.flat_area_m2 > 0.10


def test_luggage_rack_deflection_formula() -> None:
    item = ENGINE.process(_spec("luggage_rack"))[0]
    rack = item.rack
    assert rack is not None
    inner = rack.tube_diameter - 2.0 * rack.tube_wall
    inertia = math.pi * (rack.tube_diameter**4 - inner**4) / 64.0
    load = rack.rated_load_kg * GRAVITY / rack.tube_count / rack.span
    expected = 5.0 * load * rack.span**4 / (384.0 * STAINLESS_MODULUS * inertia)
    assert rack.moment_inertia == pytest.approx(inertia)
    assert rack.deflection == pytest.approx(expected)
    assert rack.deflection <= rack.span / 300.0 + 1e-9
    assert rack.capacity_kg >= 50.0
    assert item.stainless_weight_kg > 0.0


def test_vanity_solid_surface_and_basin() -> None:
    item = ENGINE.process(_spec("vanity"))[0]
    assert item.top is not None and item.top.kind == "solid_surface"
    assert item.top.thickness in (12.0, 20.0)
    backsplash = item.part("backsplash")
    assert backsplash is not None and backsplash.width >= 50.0
    assert len(item.openings) == 1
    assert item.openings[0].area_m2 == pytest.approx(item.basin.area_m2)
    assert item.basin_margin_mm >= 60.0
    assert item.basin_area_ratio <= 0.35
    solid = sum(part.area_m2 for part in item.parts if item.materials[part.material_id].is_solid)
    assert item.solid_surface_area_m2 == pytest.approx(solid)


def test_hardware_counts_follow_door_height_and_drawer_depth() -> None:
    for _, design in generate_specs(10, SEED):
        item = ENGINE.process(design)[0]
        assert item.hinge_count == item.required_hinge_count
        if item.drawer_count:
            assert item.slide_length >= item.drawer_depth_mm
        assert item.handle_pitch in (128.0, 160.0)


def test_fire_rating_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    body_id = design["items"][0]["body"]
    next(row for row in design["materials"] if row["id"] == body_id)["fire_rating"] = "B2"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FIRE_RATING" in _failed_ids(result)


def test_abrasion_class_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    design["items"][0]["abrasion_cycles"] = 500
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ABRASION_CLASS" in _failed_ids(result)


def test_room_dimension_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    design["items"][0]["depth_mm"] = 700
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ROOM_DIMENSION" in _failed_ids(result)


def test_luggage_load_rule(tmp_path: Path) -> None:
    design = _spec("luggage_rack")
    design["items"][0]["rack"]["rated_load_kg"] = 400
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "LUGGAGE_LOAD" in _failed_ids(result)


def test_vanity_waterproof_rule(tmp_path: Path) -> None:
    design = _spec("vanity")
    design["items"][0]["countertop"]["backsplash_height_mm"] = 40
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "VANITY_WATERPROOF" in _failed_ids(result)


def test_hardware_config_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    design["items"][0]["hardware"]["hinge_count"] = 0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HARDWARE_CONFIG" in _failed_ids(result)


def test_moisture_protection_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    design["items"][0]["ground_clearance_mm"] = 40
    design["items"][0]["moisture_pad"] = False
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "MOISTURE_PROTECTION" in _failed_ids(result)


def test_veneer_area_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    design["items"][0]["veneer_faces"] = "none"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "VENEER_AREA" in _failed_ids(result)


def test_sheet_fit_rule(tmp_path: Path) -> None:
    design = _spec("wardrobe")
    design["items"][0]["width_mm"] = 2600
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_edge_band_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["edge_band_mm"] = 5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_BAND_SPEC" in _failed_ids(result)


def test_sheet_spacing_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["sheet_spacing_mm"] = 1.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_SPACING_RANGE" in _failed_ids(result)


def test_saw_kerf_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["saw_kerf_mm"] = 6.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SAW_KERF_RANGE" in _failed_ids(result)


def test_door_gap_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["door_gap_mm"] = 6.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DOOR_GAP_RANGE" in _failed_ids(result)


def test_solid_surface_thickness_rule(tmp_path: Path) -> None:
    design = _spec("vanity")
    for material in design["materials"]:
        if material["kind"] == "solid_surface":
            material["thickness"] = 15.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SOLID_SURFACE_THICKNESS" in _failed_ids(result)


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "FIRE_RATING",
        "ABRASION_CLASS",
        "ROOM_DIMENSION",
        "LUGGAGE_LOAD",
        "VANITY_WATERPROOF",
        "HARDWARE_CONFIG",
        "MOISTURE_PROTECTION",
        "VENEER_AREA",
        "SHEET_FIT",
        "EDGE_BAND_SPEC",
        "SHEET_SPACING_RANGE",
        "SAW_KERF_RANGE",
        "DOOR_GAP_RANGE",
        "SOLID_SURFACE_THICKNESS",
    } <= evaluated


def test_quote_conservation_and_lines(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"EDGE", "HINGE", "HANDLE", "CUT", "EDGE-LABOR", "CNC", "LAMINATE", "PAINT", "ASSEMBLY", "SETUP"} <= ids
    assert any(line_id.startswith("MATERIAL-") for line_id in ids)
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["edge"] + hours["cnc"] + hours["laminate"] + hours["paint"] + hours["assembly"], abs=1e-3
    )
    totals = quote["totals"]
    assert totals["veneer_area_m2"] == pytest.approx(
        sum(row["veneer_area_m2"] * row["quantity"] for row in quote["items"]), abs=1e-4
    )
    assert totals["stainless_weight_kg"] > 0


def test_quote_counts_glass_door(tmp_path: Path) -> None:
    design = _spec("wine_cabinet")
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["totals"]["glass_area_m2"] > 0
    assert any(line["id"] == "GLASS" for line in quote["lines"])


def test_nesting_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    for sheet in nesting["sheets"]:
        placements = sheet["placements"]
        for index, first in enumerate(placements):
            for second in placements[index + 1 :]:
                dx = max(first["x_mm"] - (second["x_mm"] + second["length_mm"]), second["x_mm"] - (first["x_mm"] + first["length_mm"]), 0.0)
                dy = max(first["y_mm"] - (second["y_mm"] + second["width_mm"]), second["y_mm"] - (first["y_mm"] + first["width_mm"]), 0.0)
                assert max(dx, dy) >= spacing - 1e-6


def test_dxf_layers_and_entities(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P2.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "EDGE", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    vanity = ENGINE.process(design)[1]
    assert len(cut_entities) >= len(vanity.parts) + len(vanity.openings)


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "结构与承重校核" in headings
    assert "成本拆分" in headings
    assert "DXF 文件清单" in headings
    assert len(document.tables) >= 5
    assert len([rel for rel in document.part.rels.values() if "image" in rel.reltype]) >= 2


def test_evidence_records_docx_sha(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    artifacts = {artifact["name"]: artifact for artifact in result.evidence["artifacts"]}
    from core.hashing import sha256_bytes

    assert artifacts["product.docx"]["sha256"] == sha256_bytes((tmp_path / "out" / "product.docx").read_bytes())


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


def test_generate_specs_are_byte_identical_for_same_seed() -> None:
    first = json.dumps(generate_specs(10, SEED), ensure_ascii=False, sort_keys=True)
    second = json.dumps(generate_specs(10, SEED), ensure_ascii=False, sort_keys=True)
    assert first == second
