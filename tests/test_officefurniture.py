"""办公家具垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.officefurniture import get_vertical
from verticals.officefurniture.generator import CATEGORIES, design_passes, generate_specs
from verticals.officefurniture.model import required_cable_holes
from verticals.officefurniture.process import OfficeFurnitureProcessEngine

_HERE = Path(__file__).parents[1] / "verticals" / "officefurniture" / "samples"
DESK = _HERE / "office-desk.json"
CABINET = _HERE / "file-cabinet.json"
SCREEN = _HERE / "screen.json"
SEED = 20261222


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"officefurniture-{key}-001.json"]


def _run(tmp_path: Path, design: dict):
    path = tmp_path / "design.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_vertical(get_vertical(), path, tmp_path / "out")


def _failed_ids(result) -> set[str]:
    return {check["id"] for check in result.evidence["checks"] if check["status"] == "FAIL"}


@pytest.fixture()
def design() -> dict:
    return _load(DESK)


@pytest.fixture()
def cabinet() -> dict:
    return _load(CABINET)


def test_samples_match_input_contract() -> None:
    registry = ContractRegistry.with_core_contracts()
    vertical = get_vertical()
    registry.add_directory(vertical.contract_directory)
    for path in (DESK, CABINET, SCREEN):
        assert registry.validate(parse_ref(vertical.input_contract), _load(path)) == []


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in (
        "cutlist.csv",
        "nesting.json",
        "nesting.svg",
        "quote.json",
        "quote.md",
        "product.docx",
        "report.html",
        "P1.dxf",
    ):
        assert (tmp_path / "out" / name).is_file()


def test_desk_parts_and_knee_clearance(design: dict) -> None:
    item = OfficeFurnitureProcessEngine().process(design)[0]
    assert item.structure == "desk"
    assert [part.role for part in item.parts] == ["台面", "左侧板", "右侧板", "前挡板"]
    assert item.flat_area_m2 == pytest.approx(sum(part.area_m2 for part in item.parts))
    assert item.knee_clearance_height == pytest.approx(730.0 - 18.0 - 60.0)
    assert item.knee_clearance_width == pytest.approx(1400.0 - 2 * 18.0)
    assert item.knee_clearance_depth == pytest.approx(700.0 - 18.0)
    assert item.required_cable_holes == required_cable_holes(1400.0) == 2
    assert item.cable_hole_count == 2
    assert len([hole for hole in item.holes if hole.kind == "cable"]) == 2
    assert item.weight_kg == pytest.approx(item.board_area_m2 * 0.018 * 700.0)


def test_cabinet_steel_weight_and_capacity(cabinet: dict) -> None:
    item = OfficeFurnitureProcessEngine().process(cabinet)[0]
    assert item.structure == "cabinet"
    roles = [part.role for part in item.parts]
    assert roles == ["顶板", "底板", "左侧板", "右侧板", "背板", "层板", "门板", "抽屉面板"]
    assert item.shelf_count == 3
    assert item.shelf_capacity_kg == 40.0
    assert item.cabinet_capacity_kg == 120.0
    expected = item.steel_area_m2 * (1.2 / 1000.0) * 7850.0
    assert item.steel_weight_kg == pytest.approx(expected)
    assert item.weight_kg == pytest.approx(item.steel_weight_kg)
    assert item.required_hinges == 3
    assert item.hinge_count == 3
    assert any(hole.kind == "system" for hole in item.holes)
    assert any(hole.kind == "hinge" for hole in item.holes)


def test_screen_modules_and_aluminum() -> None:
    item = OfficeFurnitureProcessEngine().process(_load(SCREEN))[0]
    assert item.structure == "screen"
    assert item.module_count == 2
    assert item.required_modules == 2
    assert item.module_width == pytest.approx(1200.0)
    assert item.frame_length_mm == pytest.approx(2 * (1200.0 + 1500.0) * 2)
    assert item.aluminum_length_m == pytest.approx(10.8)
    assert item.fabric_area_m2 == pytest.approx(1200.0 * 1340.0 * 2 / 1_000_000.0)
    assert item.fabric_weight_kg == pytest.approx(item.fabric_area_m2 * 0.001 * 330.0)


def test_desk_height_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["height_mm"] = 700.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DESK_HEIGHT" in _failed_ids(result)


def test_knee_clearance_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["beam_height_mm"] = 150.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "KNEE_CLEARANCE" in _failed_ids(result)


def test_cable_management_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["cable"]["holes"] = 0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CABLE_MANAGEMENT" in _failed_ids(result)


def test_cable_diameter_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["cable"]["diameter_mm"] = 40.0
    design["items"][0]["cable"]["edge_margin_mm"] = 20.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CABLE_MANAGEMENT" in _failed_ids(result)


def test_screen_module_rule(tmp_path: Path) -> None:
    design = _load(SCREEN)
    design["items"][0]["screen"]["module_count"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SCREEN_MODULE" in _failed_ids(result)


def test_cabinet_load_rule(tmp_path: Path, cabinet: dict) -> None:
    cabinet["items"][0]["load"]["shelf_load_kg"] = 60.0
    result = _run(tmp_path, cabinet)
    assert result.verdict == "FAIL"
    assert "CABINET_LOAD" in _failed_ids(result)


def test_anti_tip_rule(tmp_path: Path, cabinet: dict) -> None:
    item = OfficeFurnitureProcessEngine().process(cabinet)[0]
    cabinet["items"][0]["load"]["open_drawers"] = 2
    cabinet["items"][0]["load"]["counterweight_kg"] = 0.0
    failed = _run(tmp_path, cabinet)
    assert failed.verdict == "FAIL"
    assert "ANTI_TIP" in _failed_ids(failed)

    safe = _load(CABINET)
    safe["items"][0]["load"]["open_drawers"] = 2
    safe["items"][0]["load"]["counterweight_kg"] = round(item.weight_kg * 0.12, 1)
    passed_run = _run(tmp_path / "safe", safe)
    assert passed_run.verdict == "PASS"
    assert "ANTI_TIP" not in _failed_ids(passed_run)


def test_fire_rating_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["fire_rating"] = "B2"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FIRE_RATING" in _failed_ids(result)


def test_hardware_hole_rule(tmp_path: Path, cabinet: dict) -> None:
    cabinet["items"][0]["hardware"]["hinge_count"] = 2
    result = _run(tmp_path, cabinet)
    assert result.verdict == "FAIL"
    assert "HARDWARE_HOLE" in _failed_ids(result)

    spacing = _load(CABINET)
    spacing["items"][0]["hardware"]["system_hole_spacing_mm"] = 30.0
    result = _run(tmp_path / "spacing", spacing)
    assert result.verdict == "FAIL"
    assert "HARDWARE_HOLE" in _failed_ids(result)


def test_corner_radius_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["corner_radius_mm"] = 30.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CORNER_RADIUS" in _failed_ids(result)

    tiny = _load(DESK)
    tiny["items"][0]["corner_radius_mm"] = 1.0
    result = _run(tmp_path / "tiny", tiny)
    assert result.verdict == "FAIL"
    assert "CORNER_RADIUS" in _failed_ids(result)


def test_lift_range_rule(tmp_path: Path) -> None:
    design = _spec("height_adjustable_desk")
    design["items"][0]["lift"]["stroke_mm"] = 150.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "LIFT_RANGE" in _failed_ids(result)


def test_steel_thickness_rule(tmp_path: Path, cabinet: dict) -> None:
    cabinet["materials"][0]["thickness"] = 1.6
    result = _run(tmp_path, cabinet)
    assert result.verdict == "FAIL"
    assert "STEEL_THICKNESS" in _failed_ids(result)


def test_sheet_fit_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 2600.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_process_range_rules(tmp_path: Path, design: dict) -> None:
    design["process"]["edge_band_thickness_mm"] = 4.0
    design["process"]["sheet_spacing_mm"] = 25.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "EDGE_BAND_SPEC" in failed
    assert "SHEET_SPACING_RANGE" in failed


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "DESK_HEIGHT",
        "KNEE_CLEARANCE",
        "CABLE_MANAGEMENT",
        "SCREEN_MODULE",
        "CABINET_LOAD",
        "ANTI_TIP",
        "FIRE_RATING",
        "HARDWARE_HOLE",
        "CORNER_RADIUS",
        "LIFT_RANGE",
        "STEEL_THICKNESS",
        "SHEET_FIT",
        "EDGE_BAND_SPEC",
        "SHEET_SPACING_RANGE",
    } <= evaluated
    statuses = {check["status"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert "NOT_VERIFIED" not in statuses


def test_quote_conservation_and_cabinet_lines(tmp_path: Path, cabinet: dict) -> None:
    _run(tmp_path, cabinet)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(
        quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01
    )
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "EDGE-BAND", "CNC", "BEND", "PAINT", "ASSEMBLY", "SETUP"} <= ids
    kinds = {row["kind"] for row in quote["hardware"]}
    assert {"hinge", "slide", "lock"} <= kinds
    assert quote["materials"][0]["pricing_unit"] == "kg"
    assert quote["materials"][0]["weight_kg"] > 0
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["edge_band"] + hours["cnc"] + hours["bend"] + hours["paint"] + hours["assembly"], abs=1e-3
    )


def test_screen_quote_has_fabric_and_aluminum(tmp_path: Path) -> None:
    _run(tmp_path, _load(SCREEN))
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    kinds = {row["kind"] for row in quote["auxiliary"]}
    assert kinds == {"fabric", "aluminum"}
    assert any(line["id"].startswith("AUX-") for line in quote["lines"])
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)


def test_nesting_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    assert nesting["totals"]["sheets"] >= 1
    for sheet in nesting["sheets"]:
        placements = sheet["placements"]
        for index, first in enumerate(placements):
            for second in placements[index + 1 :]:
                dx = max(
                    first["x_mm"] - (second["x_mm"] + second["length_mm"]),
                    second["x_mm"] - (first["x_mm"] + first["length_mm"]),
                    0.0,
                )
                dy = max(
                    first["y_mm"] - (second["y_mm"] + second["width_mm"]),
                    second["y_mm"] - (first["y_mm"] + first["width_mm"]),
                    0.0,
                )
                assert max(dx, dy) >= spacing - 1e-6


def test_dxf_layers_and_entities(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "EDGE", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "LINE", "CIRCLE", "TEXT"} <= types
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    item = OfficeFurnitureProcessEngine().process(design)[0]
    assert len(cut_entities) >= len(item.parts)
    holes = list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))
    assert len(holes) == item.hole_count


def test_cabinet_dxf_has_system_holes(tmp_path: Path, cabinet: dict) -> None:
    _run(tmp_path, cabinet)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    item = OfficeFurnitureProcessEngine().process(cabinet)[0]
    circles = list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))
    assert len(circles) == item.hole_count
    assert item.hole_count > 20


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "人体工学与五金" in headings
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


def test_generate_specs_are_deterministic() -> None:
    first = generate_specs(20, SEED)
    second = generate_specs(20, SEED)
    assert [json.dumps(design, sort_keys=True, ensure_ascii=False) for _, design in first] == [
        json.dumps(design, sort_keys=True, ensure_ascii=False) for _, design in second
    ]
