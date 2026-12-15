"""养老家具垂直：几何、适老规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import io
import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument
from PIL import Image

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.seniorfurniture import get_vertical
from verticals.seniorfurniture.generator import CATEGORIES, design_passes, generate_specs
from verticals.seniorfurniture.model import (
    ALUMINUM_E,
    HANDRAIL_POINT_LOAD_N,
    HANDRAIL_TUBES,
    shelf_capacity,
    tube_inertia_mm4,
    tube_mass_per_m,
)
from verticals.seniorfurniture.process import SeniorFurnitureProcessEngine

SAMPLES = Path(__file__).parents[1] / "verticals" / "seniorfurniture" / "samples"
SAMPLE = SAMPLES / "handrail-cabinet.json"
WET_SAMPLE = SAMPLES / "bathroom-cabinet.json"
SEED = 20261224

RULE_IDS = (
    "CORNER_RADIUS",
    "HANDRAIL_SPEC",
    "HANDRAIL_LOAD",
    "WORKTOP_HEIGHT",
    "ANTI_PINCH",
    "EASY_CLEAN",
    "CABINET_LOAD",
    "HANDLE_SPEC",
    "OPENING_FORCE",
    "DOOR_HINGE",
    "SHEET_FIT",
    "EDGE_BAND_SPEC",
    "SHEET_SPACING_RANGE",
    "SAW_KERF_RANGE",
)


def _sample(path: Path = SAMPLE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"seniorfurniture-{key}-001.json"]


def _run(tmp_path: Path, design: dict):
    path = tmp_path / "design.json"
    path.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_vertical(get_vertical(), path, tmp_path / "out")


def _failed_ids(result) -> set[str]:
    return {check["id"] for check in result.evidence["checks"] if check["status"] == "FAIL"}


@pytest.fixture()
def design() -> dict:
    return _sample()


def test_samples_match_input_contract(design: dict) -> None:
    registry = ContractRegistry.with_core_contracts()
    vertical = get_vertical()
    registry.add_directory(vertical.contract_directory)
    assert registry.validate(parse_ref(vertical.input_contract), design) == []
    assert registry.validate(parse_ref(vertical.input_contract), _sample(WET_SAMPLE)) == []


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_wet_cabinet_pipeline_passes(tmp_path: Path) -> None:
    result = _run(tmp_path, _sample(WET_SAMPLE))
    assert result.verdict == "PASS"
    item = SeniorFurnitureProcessEngine().process(_sample(WET_SAMPLE))[0]
    assert item.part("backsplash") is not None
    assert item.openings and item.openings[0].kind == "basin"
    assert [hole.kind for hole in item.holes].count("drain") == 1


def test_carcass_parts_and_dimensions(design: dict) -> None:
    item = SeniorFurnitureProcessEngine().process(design)[0]
    assert item.structure == "carcass"
    keys = [part.key for part in item.parts]
    assert keys == [
        "side",
        "top_plate",
        "bottom_plate",
        "back_panel",
        "shelf",
        "door",
        "drawer_front",
        "kick_strip",
        "worktop",
        "handrail_bar",
        "handrail_post",
    ]
    assert item.body_height == pytest.approx(680.0 - 100.0 - 18.0)
    assert item.inner_width == pytest.approx(1200.0 - 2 * 18.0)
    assert item.door_height == pytest.approx(item.body_height - (150.0 + 3.0))
    assert item.door_width == pytest.approx((1200.0 - 4.0) / 2)
    assert item.piece_count == sum(part.quantity for part in item.parts)
    assert item.part("side").quantity == 2
    assert item.part("shelf").quantity == 2
    assert item.part("handrail_post").quantity == 3
    assert item.flat_area_m2 == pytest.approx(sum(part.area_m2 for part in item.sheet_parts))
    assert item.aluminum_length_m == pytest.approx((1200.0 + 3 * 180.0 + 1200.0) / 1000.0)


def test_table_parts_and_knee_clearance() -> None:
    design = _spec("dining_table")
    item = SeniorFurnitureProcessEngine().process(design)[0]
    assert item.structure == "table"
    assert [part.key for part in item.parts] == ["worktop", "leg", "stretcher_long", "stretcher_short"]
    assert item.part("leg").quantity == 4
    assert item.knee_clearance == pytest.approx(item.height - item.top_thickness - item.apron_height)
    assert item.knee_clearance >= 680.0
    assert item.door_count == 0 and item.hardware["hinge"] == 0


def test_weight_is_area_times_thickness_times_density(design: dict) -> None:
    item = SeniorFurnitureProcessEngine().process(design)[0]
    expected = 0.0
    for part in item.sheet_parts:
        material = item.material_of(part.material_id)
        assert material is not None
        expected += part.area_m2 * (material.thickness / 1000.0) * material.density
    assert item.board_weight_kg + item.stone_weight_kg == pytest.approx(expected)
    rail = item.handrail
    assert rail is not None
    expected_rail = tube_mass_per_m(rail.diameter, rail.wall) * (rail.length + 3 * rail.post_length) / 1000.0
    assert item.aluminum_weight_kg == pytest.approx(expected_rail + 1.2 * item.part("kick_strip").mass_per_m)
    assert item.weight_kg == pytest.approx(item.board_weight_kg + item.stone_weight_kg + item.aluminum_weight_kg)
    assert item.shelf_capacity_kg == shelf_capacity("eco_board", 18.0) == 25.0
    assert item.cabinet_capacity_kg == pytest.approx(2 * 25.0)


def test_handrail_deflection_is_simply_supported_beam(design: dict) -> None:
    rail = SeniorFurnitureProcessEngine().process(design)[0].handrail
    assert rail is not None
    inertia = tube_inertia_mm4(rail.diameter, HANDRAIL_TUBES[rail.diameter])
    assert rail.inertia_mm4 == pytest.approx(inertia)
    expected = HANDRAIL_POINT_LOAD_N * rail.span**3 / (48.0 * ALUMINUM_E * inertia)
    assert rail.deflection_mm == pytest.approx(expected)
    assert rail.deflection_limit_mm == pytest.approx(rail.span / 200.0)
    assert rail.deflection_mm <= rail.deflection_limit_mm
    assert rail.mass_per_m == pytest.approx(tube_mass_per_m(rail.diameter, rail.wall))
    assert 1.0 <= rail.mass_per_m <= 1.6


def test_corner_radius_window(design: dict) -> None:
    item = SeniorFurnitureProcessEngine().process(design)[0]
    exposed = [part for part in item.parts if part.exposed]
    assert {part.key for part in exposed} == {"side", "door", "drawer_front", "worktop"}
    for part in exposed:
        material = item.material_of(part.material_id)
        assert material is not None
        assert 10.0 <= item.corner_radius <= material.thickness
    assert item.top_front_radius >= 15.0


def test_rule_corner_radius_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["corner_radius_mm"] = 5.0
    design["items"][0]["top_front_radius_mm"] = 10.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CORNER_RADIUS" in _failed_ids(result)


def test_rule_handrail_spec_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["handrail"]["height_mm"] = 950.0
    design["items"][0]["handrail"]["wall_gap_mm"] = 20.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HANDRAIL_SPEC" in _failed_ids(result)


def test_rule_handrail_load_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["handrail"]["support_count"] = 2
    design["items"][0]["handrail"]["rated_load_kn"] = 0.8
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HANDRAIL_LOAD" in _failed_ids(result)


def test_rule_worktop_height_fails(tmp_path: Path) -> None:
    design = _sample(WET_SAMPLE)
    design["items"][0]["height_mm"] = 900.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WORKTOP_HEIGHT" in _failed_ids(result)


def test_rule_anti_pinch_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["door_gap_mm"] = 12.0
    design["items"][0]["drawer_gap_mm"] = 12.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ANTI_PINCH" in _failed_ids(result)


def test_rule_easy_clean_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["plinth_recess_mm"] = 10.0
    design["items"][0]["top_joint_count"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EASY_CLEAN" in _failed_ids(result)


def test_rule_cabinet_load_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["shelf_load_kg"] = 60.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CABINET_LOAD" in _failed_ids(result)


def test_rule_handle_spec_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["handle_type"] = "knob"
    design["items"][0]["handle_length_mm"] = 90.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HANDLE_SPEC" in _failed_ids(result)


def test_rule_opening_force_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["opening_force_n"] = 30.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "OPENING_FORCE" in _failed_ids(result)


def test_rule_door_hinge_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["hinge_count"] = 3
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DOOR_HINGE" in _failed_ids(result)


def test_rule_sheet_fit_fails(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 2600.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_rule_process_ranges_fail(tmp_path: Path, design: dict) -> None:
    design["process"]["edge_band_thickness_mm"] = 3.5
    design["process"]["sheet_spacing_mm"] = 1.0
    design["process"]["saw_kerf_mm"] = 6.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert {"EDGE_BAND_SPEC", "SHEET_SPACING_RANGE", "SAW_KERF_RANGE"} <= failed


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert set(RULE_IDS) <= evaluated


def test_quote_conservation_and_lines(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(
        quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01
    )
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "EDGE-BAND", "CNC", "ASSEMBLY", "SETUP"} <= ids
    assert any(line_id.startswith("MATERIAL-") for line_id in ids)
    assert any(line_id.startswith("AUX-") for line_id in ids)
    assert {"HARDWARE-HINGE", "HARDWARE-SLIDE", "HARDWARE-HANDLE", "HARDWARE-BRACKET"} <= ids
    assert quote["auxiliary"][0]["unit"] == "m"
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["edge_band"] + hours["cnc"] + hours["assembly"], abs=1e-3
    )
    row = quote["items"][0]
    assert row["aluminum_length_m"] == pytest.approx(2.94)
    assert row["hardware"] == {"hinge": 4, "slide": 1, "handle": 3, "bracket": 3}


def test_nesting_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    assert nesting["unplaced"] == []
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
    item = SeniorFurnitureProcessEngine().process(design)[0]
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    assert len(cut_entities) == len(item.sheet_parts)
    hole_entities = list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))
    assert len(hole_entities) == item.hole_count
    assert len(list(document.modelspace().query('LINE[layer=="EDGE"]'))) == sum(
        len(part.edge_band_sides) for part in item.sheet_parts
    )


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "部件与下料示意" in headings
    assert "单件清单（BOM）" in headings
    assert "适老安全校核" in headings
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


def test_generate_specs_are_reproducible() -> None:
    first = [json.dumps(design, ensure_ascii=False, sort_keys=True) for _, design in generate_specs(50, SEED)]
    second = [json.dumps(design, ensure_ascii=False, sort_keys=True) for _, design in generate_specs(50, SEED)]
    assert first == second


def test_summarize_returns_chinese_category_and_size() -> None:
    name, design = generate_specs(10, SEED)[0]
    summary = get_vertical().summarize(design, name)
    assert summary["category"] == "适老衣柜"
    assert summary["size"] == f"{design['items'][0]['width_mm']:g}×{design['items'][0]['height_mm']:g}"


def test_thumbnails_render_for_every_spec() -> None:
    vertical = get_vertical()
    for name, design in generate_specs(50, SEED):
        payload = vertical.thumbnail(design)
        assert payload[:8] == b"\x89PNG\r\n\x1a\n", name
        image = Image.open(io.BytesIO(payload))
        assert image.width == 320
        assert image.height > 0
