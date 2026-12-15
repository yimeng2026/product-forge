"""医疗家具垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import copy
import io
import json
from functools import lru_cache
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument
from PIL import Image

from core.contracts import ContractRegistry, parse_ref
from core.hashing import sha256_bytes
from core.pipeline import run_vertical
from verticals.medicalfurniture import get_vertical
from verticals.medicalfurniture.generator import CATEGORIES, design_passes, generate_specs, summarize_design
from verticals.medicalfurniture.model import DENSITY, required_hinges, shelf_capacity, worktop_capacity
from verticals.medicalfurniture.process import MedicalFurnitureProcessEngine

SAMPLES = Path(__file__).parents[1] / "verticals" / "medicalfurniture" / "samples"
SAMPLE = SAMPLES / "nurse-station.json"
SINK_SAMPLE = SAMPLES / "scrub-sink-cabinet.json"
BENCH_SAMPLE = SAMPLES / "waiting-bench.json"
SEED = 20261224

RULE_IDS = {
    "ANTIBACTERIAL",
    "CABINET_LOAD",
    "WORKTOP_LOAD",
    "ERGONOMIC_HEIGHT",
    "CLEAN_GAP",
    "FIRE_RATING",
    "UTILITY_HOLES",
    "SINK_CUTOUT",
    "CORNER_RADIUS",
    "DOOR_HINGE",
    "VENTILATION",
    "EDGE_BAND_SPEC",
    "SHEET_FIT",
    "SHEET_SPACING_RANGE",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _generated() -> tuple[tuple[str, dict], ...]:
    return tuple((name, copy.deepcopy(design)) for name, design in generate_specs(10, SEED))


def _spec(key: str) -> dict:
    return copy.deepcopy(dict(_generated())[f"medicalfurniture-{key}-001.json"])


def _run(tmp_path: Path, design: dict):
    path = tmp_path / "design.json"
    path.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_vertical(get_vertical(), path, tmp_path / "out")


def _failed_ids(result) -> set[str]:
    return {check["id"] for check in result.evidence["checks"] if check["status"] == "FAIL"}


@pytest.fixture()
def design() -> dict:
    return _load(SAMPLE)


@pytest.fixture()
def sink_design() -> dict:
    return _load(SINK_SAMPLE)


@pytest.fixture()
def bench_design() -> dict:
    return _load(BENCH_SAMPLE)


def test_sample_matches_input_contract(design: dict) -> None:
    registry = ContractRegistry.with_core_contracts()
    vertical = get_vertical()
    registry.add_directory(vertical.contract_directory)
    assert registry.validate(parse_ref(vertical.input_contract), design) == []


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_station_parts_and_areas(design: dict) -> None:
    item = MedicalFurnitureProcessEngine().process(design)[0]
    assert item.structure == "station"
    roles = [part.role for part in item.parts]
    assert roles == ["低位工作台面", "高位台面", "挡水", "前面板", "侧板", "背板", "踢脚板"]
    assert item.part("worktop").width == pytest.approx(350.0)
    assert item.part("counter").width == pytest.approx(300.0)
    assert item.part("front_panel").length == pytest.approx(2040.0 - 2 * 18.0)
    assert item.part("front_panel").width == pytest.approx(1080.0 - 12.0 - 100.0)
    expected_board = (2004.0 * 968.0 + 2 * 650.0 * 968.0 + 2004.0 * 618.0 + 2004.0 * 100.0) / 1_000_000.0
    assert item.board_area_m2 == pytest.approx(expected_board)
    expected_stone = (2040.0 * 350.0 + 2040.0 * 300.0 + 2040.0 * 80.0) / 1_000_000.0
    assert item.stone_area_m2 == pytest.approx(expected_stone)
    assert item.flat_area_m2 == pytest.approx(item.board_area_m2 + item.stone_area_m2)
    assert item.aluminum_length_m == pytest.approx(2 * (2040.0 + 650.0) / 1000.0)
    assert item.aluminum_weight_kg == pytest.approx(item.aluminum_length_m * 1.65)


def test_stainless_weight_and_bend_length(sink_design: dict) -> None:
    item = MedicalFurnitureProcessEngine().process(sink_design)[0]
    expected = 0.0
    for part in item.steel_parts:
        material = item.material_of(part.material_id)
        expected += part.area_m2 * (material.thickness / 1000.0) * material.density
    assert item.steel_weight_kg == pytest.approx(expected)
    assert expected > 0
    assert item.steel_area_m2 == pytest.approx(sum(part.area_m2 for part in item.steel_parts))
    assert item.weight_kg == pytest.approx(item.steel_weight_kg + item.stone_weight_kg + item.board_weight_kg)
    assert DENSITY["ss304"] == 7930.0
    assert item.bend_length_mm == pytest.approx(sum(part.bend_length_mm for part in item.parts))
    assert item.weld_length_mm == pytest.approx(sum(part.weld_length_mm for part in item.parts))
    door = item.part("door")
    assert door.bend_length_mm == pytest.approx(2.0 * (door.length + door.width) * door.quantity)
    basin = item.part("basin_bowl")
    assert (basin.length, basin.width) == pytest.approx((470.0 + 2 * 180.0, 290.0 + 2 * 180.0))


def test_shelf_and_worktop_capacity_tables(sink_design: dict) -> None:
    item = MedicalFurnitureProcessEngine().process(sink_design)[0]
    assert shelf_capacity("ss304", 1.2) == 45.0
    assert shelf_capacity("antibacterial", 18.0) == 30.0
    assert shelf_capacity("antibacterial", 25.0) == 45.0
    assert shelf_capacity("ss304", 1.0) == 35.0
    assert shelf_capacity("ss304", 1.5) == 60.0
    assert item.shelf_capacity_kg == 45.0
    assert item.cabinet_capacity_kg == pytest.approx(item.shelf_count * item.shelf_capacity_kg)
    assert worktop_capacity("solid_surface", 12.0) == pytest.approx(204.0)
    assert worktop_capacity("solid_surface", 20.0) == pytest.approx(340.0)
    assert item.worktop_capacity_kg_m2 == pytest.approx(204.0)
    assert item.door_height_mm == pytest.approx(848.0 - 2 * 2.5)
    assert item.required_hinges == required_hinges(item.door_height_mm) == 2


def test_utility_hole_geometry(design: dict) -> None:
    item = MedicalFurnitureProcessEngine().process(design)[0]
    holes = [hole for hole in item.holes if hole.kind == "utility"]
    assert len(holes) == 2 == item.utility_hole_count
    worktop = item.part("worktop")
    assert [hole.part_id for hole in holes] == [worktop.id, worktop.id]
    assert holes[0].x == pytest.approx((2040.0 - 470.0) / 2.0)
    assert holes[1].x == pytest.approx(holes[0].x + 470.0)
    assert holes[0].y == pytest.approx(worktop.width - (110.0 + 30.0))
    assert holes[1].x - holes[0].x == pytest.approx(470.0)
    assert min(worktop.width - hole.y - hole.radius for hole in holes) == pytest.approx(110.0)


def test_sink_cutout_geometry(sink_design: dict) -> None:
    item = MedicalFurnitureProcessEngine().process(sink_design)[0]
    opening = item.sink_opening
    assert opening is not None
    assert (opening.width, opening.height) == pytest.approx((470.0, 290.0))
    assert opening.x == pytest.approx((910.0 - 470.0) / 2.0)
    assert opening.y == pytest.approx(120.0)
    assert item.sink_cutout_margin_mm == pytest.approx(120.0)
    assert item.sink_cutout_ratio == pytest.approx(470.0 * 290.0 / (910.0 * 570.0))
    faucet = item.faucet_holes
    assert len(faucet) == 1
    assert faucet[0].diameter == pytest.approx(28.0)
    assert faucet[0].y - faucet[0].radius - (opening.y + opening.height) == pytest.approx(40.0)
    assert item.hardware["faucet"] == 1


def test_vent_holes_geometry() -> None:
    item = MedicalFurnitureProcessEngine().process(_spec("linen_cabinet"))[0]
    vents = item.vent_holes
    assert len(vents) == item.vent_hole_count >= 2
    door = item.door_part
    assert all(hole.part_id == door.id for hole in vents)
    assert all(0 < hole.x < door.length and 0 < hole.y < door.width for hole in vents)
    assert item.vent_area_ratio == pytest.approx(
        sum(3.141592653589793 * hole.radius**2 for hole in vents) / (door.length * door.width)
    )
    assert 0.01 <= item.vent_area_ratio <= 0.15


def test_seat_bench_parts_and_frame(bench_design: dict) -> None:
    item = MedicalFurnitureProcessEngine().process(bench_design)[0]
    assert item.structure == "seat_bench"
    seat = item.part("seat_board")
    back = item.part("back_board")
    assert seat.quantity == back.quantity == 4
    assert seat.length == pytest.approx((1870.0 - 5 * 8.0) / 4.0)
    assert seat.width == pytest.approx(430.0)
    assert back.width == pytest.approx(330.0)
    supports = item.seat_count + 1
    expected_frame = 2 * supports * 420.0 + 2 * 1870.0 + supports * 430.0 + 2 * supports * (420.0 + 330.0)
    assert item.frame_length_mm == pytest.approx(expected_frame)
    assert item.aluminum_length_m == pytest.approx(expected_frame / 1000.0)
    assert len([hole for hole in item.holes if hole.kind == "mount"]) == 6


def test_antibacterial_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["antibacterial_rate"] = 90.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ANTIBACTERIAL" in _failed_ids(result)


def test_cabinet_load_rule(tmp_path: Path, sink_design: dict) -> None:
    sink_design["items"][0]["load"]["shelf_load_kg"] = 80.0
    result = _run(tmp_path, sink_design)
    assert result.verdict == "FAIL"
    assert "CABINET_LOAD" in _failed_ids(result)


def test_worktop_load_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["load"]["worktop_load_kg_m2"] = 400.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WORKTOP_LOAD" in _failed_ids(result)


def test_ergonomic_height_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["counter_height_mm"] = 1200.0
    design["items"][0]["height_mm"] = 1280.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ERGONOMIC_HEIGHT" in _failed_ids(result)


def test_clean_gap_rule(tmp_path: Path) -> None:
    design = _spec("treatment_cabinet")
    design["items"][0]["door_gap_mm"] = 3.5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CLEAN_GAP" in _failed_ids(result)


def test_soiled_cabinet_needs_pedal_and_seal(tmp_path: Path) -> None:
    design = _spec("soiled_utility_cabinet")
    design["items"][0]["foot_pedal"] = False
    design["items"][0]["sealed"] = False
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CLEAN_GAP" in _failed_ids(result)


def test_fire_rating_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["fire_rating"] = "B2"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FIRE_RATING" in _failed_ids(result)


def test_utility_holes_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["utility_holes"]["diameter_mm"] = 80.0
    design["items"][0]["utility_holes"]["spacing_mm"] = 60.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "UTILITY_HOLES" in _failed_ids(result)


def test_sink_cutout_rule(tmp_path: Path, sink_design: dict) -> None:
    sink_design["items"][0]["sink"]["edge_margin_mm"] = 60.0
    result = _run(tmp_path, sink_design)
    assert result.verdict == "FAIL"
    assert "SINK_CUTOUT" in _failed_ids(result)


def test_corner_radius_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["corner_radius_mm"] = 2.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CORNER_RADIUS" in _failed_ids(result)


def test_door_hinge_rule(tmp_path: Path, sink_design: dict) -> None:
    sink_design["items"][0]["hinges_per_door"] = 1
    result = _run(tmp_path, sink_design)
    assert result.verdict == "FAIL"
    assert "DOOR_HINGE" in _failed_ids(result)


def test_ventilation_rule(tmp_path: Path) -> None:
    design = _spec("linen_cabinet")
    design["items"][0]["vent_holes"]["count"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "VENTILATION" in _failed_ids(result)


def test_process_range_rules(tmp_path: Path, design: dict) -> None:
    design["process"]["sheet_spacing_mm"] = 1.0
    design["process"]["edge_band_thickness_mm"] = 5.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "SHEET_SPACING_RANGE" in failed
    assert "EDGE_BAND_SPEC" in failed


def test_sheet_fit_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 2600.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert RULE_IDS <= evaluated


def test_quote_conservation_and_lines(tmp_path: Path, sink_design: dict) -> None:
    _run(tmp_path, sink_design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "CNC", "BEND", "WELD", "WELD-LABOR", "ASSEMBLY", "SETUP"} <= ids
    assert any(line_id.startswith("MATERIAL-") for line_id in ids)
    assert {"HARDWARE-HINGE", "HARDWARE-HANDLE"} <= ids
    units = {row["material_id"]: row["pricing_unit"] for row in quote["materials"]}
    assert units["ss304-1.2"] == "kg"
    assert units["stone12"] == "m²"
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["edge_band"] + hours["cnc"] + hours["bend"] + hours["weld"] + hours["assembly"], abs=1e-3
    )


def test_quote_lists_aluminum_and_hardware(tmp_path: Path, bench_design: dict) -> None:
    _run(tmp_path, bench_design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert [row["kind"] for row in quote["auxiliary"]] == ["aluminum"]
    assert quote["auxiliary"][0]["unit"] == "m"
    assert quote["auxiliary"][0]["quantity"] == pytest.approx(17.59 * 4)
    ids = {line["id"] for line in quote["lines"]}
    assert {"AUX-alu40", "EDGE-BAND", "EDGE-BAND-MATERIAL"} <= ids
    assert quote["items"][0]["aluminum_length_m"] == pytest.approx(17.59)
    assert quote["materials"][0]["kind"] == "antibacterial"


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
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "EDGE", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT", "LINE"} <= types
    item = MedicalFurnitureProcessEngine().process(design)[0]
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    assert len(cut_entities) == len(item.parts) + len(item.openings)
    assert len(list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))) == len(item.holes)
    assert len(list(document.modelspace().query('LINE[layer=="EDGE"]'))) == sum(len(part.edge_band_sides) for part in item.parts)


def test_dxf_draws_sink_cutout_on_cut_layer(tmp_path: Path, sink_design: dict) -> None:
    _run(tmp_path, sink_design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    item = MedicalFurnitureProcessEngine().process(sink_design)[0]
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    assert len(cut_entities) == len(item.parts) + 1
    assert len(list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))) == len(item.holes)
    assert {"CUT", "EDGE", "HOLES", "LABEL"} <= {layer.dxf.name for layer in document.layers}


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "承载与人机校核" in headings
    assert "排版图" in headings
    assert "成本拆分" in headings
    assert "DXF 文件清单" in headings
    assert len(document.tables) >= 5
    assert len([rel for rel in document.part.rels.values() if "image" in rel.reltype]) >= 2


def test_evidence_records_docx_sha(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    artifacts = {artifact["name"]: artifact for artifact in result.evidence["artifacts"]}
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


def test_generated_specs_match_input_contract() -> None:
    registry = ContractRegistry.with_core_contracts()
    vertical = get_vertical()
    registry.add_directory(vertical.contract_directory)
    for name, design in generate_specs(10, SEED):
        assert registry.validate(parse_ref(vertical.input_contract), design) == [], name


def test_generate_specs_are_reproducible() -> None:
    first = json.dumps([design for _, design in generate_specs(20, SEED)], ensure_ascii=False, sort_keys=True)
    second = json.dumps([design for _, design in generate_specs(20, SEED)], ensure_ascii=False, sort_keys=True)
    assert first == second


def test_summarize_design() -> None:
    name, design = generate_specs(10, SEED)[0]
    summary = summarize_design(design, name)
    assert summary["category"] == "护士站"
    assert summary["size"] == f"{design['items'][0]['width_mm']:g}×{design['items'][0]['height_mm']:g}"


def test_every_spec_thumbnail_renders() -> None:
    vertical = get_vertical()
    specs = generate_specs(50, SEED)
    assert len(specs) == 50
    for name, design in specs:
        png = vertical.thumbnail(design)
        assert png[:8] == b"\x89PNG\r\n\x1a\n", name
        image = Image.open(io.BytesIO(png))
        image.load()
        assert image.width == 320
        assert image.height > 0
