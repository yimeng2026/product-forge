"""展陈/展台垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.exhibition import get_vertical
from verticals.exhibition.generator import CATEGORIES, design_passes, generate_specs
from verticals.exhibition.model import ELASTIC_MODULUS, GRAVITY, HEAT_TRANSFER_W_M2K, LED_WATT, PROFILE_INERTIA
from verticals.exhibition.process import ExhibitionProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "exhibition" / "samples" / "standard-booth.json"
SEED = 20261221


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"exhibition-{key}-001.json"]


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
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "E1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_booth_modules_and_frame(design: dict) -> None:
    item = ExhibitionProcessEngine().process(design)[0]
    assert item.structure == "booth"
    assert {part.role for part in item.parts} == {"背墙", "左侧墙", "右侧墙", "门楣标识"}
    assert item.module_count == 19
    assert item.wood_area_m2 == pytest.approx(3 * 3.0 * 2.4)
    assert item.acrylic_area_m2 == pytest.approx(0.9 * 0.4)
    assert item.flat_area_m2 == pytest.approx(sum(part.area_m2 for part in item.parts))
    expected_frame = (4.0 * item.height + 2.0 * 2.0 * (item.width + item.depth)) / 1000.0
    assert item.frame_length_m == pytest.approx(expected_frame)
    assert item.corner_count == 4 * (item.levels + 1)
    assert item.connector_count == math.ceil(expected_frame / 1.2 - 1e-9) + item.corner_count


def test_lightbox_led_count_and_heat() -> None:
    item = ExhibitionProcessEngine().process(_spec("lightbox"))[0]
    assert item.structure == "lightbox"
    columns = math.ceil(item.width / item.led_pitch_mm - 1e-9)
    rows = math.ceil(item.height / item.led_pitch_mm - 1e-9)
    assert item.led_count == columns * rows * item.faces
    assert item.power_w == pytest.approx(item.led_count * LED_WATT)
    assert item.temp_rise_k == pytest.approx(
        item.power_w / (HEAT_TRANSFER_W_M2K * 2.0 * item.face_area_m2), rel=1e-3
    )
    assert item.vent_required_cm2 == pytest.approx(item.power_w / 300.0)


def test_platform_deflection_is_physical() -> None:
    item = ExhibitionProcessEngine().process(_spec("platform"))[0]
    assert item.structure == "platform"
    load = (item.load_kg_m2 + item.panel_areal_kg_m2) * GRAVITY / 1_000_000.0 * item.beam_spacing_mm
    assert item.beam_load_n_per_mm == pytest.approx(load)
    expected = 5.0 * load * item.beam_span_mm**4 / (384.0 * ELASTIC_MODULUS * PROFILE_INERTIA[item.frame_series])
    assert item.deflection_mm == pytest.approx(expected, rel=1e-3)
    assert item.deflection_limit_mm == pytest.approx(item.beam_span_mm / 300.0)


def test_quote_conservation_and_lines(tmp_path: Path) -> None:
    _run(tmp_path, _spec("lightbox"))
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"MATERIAL-ALUMINUM", "MATERIAL-ACRYLIC", "MATERIAL-FABRIC", "MATERIAL-LED", "HARDWARE", "CUT", "CNC", "ASSEMBLY", "PRINT", "LIGHT", "SETUP"} <= ids
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["cnc"] + hours["assembly"] + hours["print"] + hours["light"], abs=1e-3
    )


def test_quote_lists_every_material_and_sheets(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert {row["kind"] for row in quote["materials"]} == {"wood_board", "aluminum", "acrylic", "fabric"}
    for row in quote["materials"]:
        assert row["amount"] == pytest.approx(row["quantity"] * row["unit_price"], abs=0.01)
        if row["kind"] in ("wood_board", "acrylic"):
            assert row["sheets"] >= 1
        else:
            assert "sheets" not in row


def test_booth_size_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 4000
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BOOTH_SIZE" in _failed_ids(result)


def test_aisle_clearance_rule(tmp_path: Path, design: dict) -> None:
    design["venue"]["aisle_width_mm"] = 1200
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "AISLE_CLEARANCE" in _failed_ids(result)


def test_structure_stability_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["ballast_kg"] = 1.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "STRUCTURE_STABILITY" in _failed_ids(result)


def test_connector_load_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["ballast_kg"] = 5000.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CONNECTOR_LOAD" in _failed_ids(result)


def test_fire_rating_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["fire_rating"] = "B2"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FIRE_RATING" in _failed_ids(result)


def test_lightbox_power_rule(tmp_path: Path) -> None:
    design = _spec("lightbox")
    design["items"][0]["led_pitch_mm"] = 40.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "LIGHTBOX_POWER" in _failed_ids(result)


def test_lightbox_heat_rule(tmp_path: Path) -> None:
    design = _spec("lightbox")
    design["items"][0]["led_pitch_mm"] = 60.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "LIGHTBOX_HEAT" in failed
    assert "LIGHTBOX_POWER" not in failed


def test_platform_load_rule(tmp_path: Path) -> None:
    design = _spec("platform")
    design["items"][0]["load_kg_m2"] = 900.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PLATFORM_LOAD" in _failed_ids(result)


def test_platform_deflection_rule(tmp_path: Path) -> None:
    design = _spec("platform")
    design["items"][0]["beam_span_mm"] = 4000.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "PLATFORM_DEFLECTION" in failed
    assert "PLATFORM_LOAD" not in failed


def test_reuse_module_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["reuse_cycles"] = 3
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "REUSE_MODULE" in _failed_ids(result)


def test_acrylic_thickness_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][2]["thickness"] = 2.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ACRYLIC_THICKNESS" in _failed_ids(result)


def test_print_area_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["graphic_ratio"] = 2.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PRINT_AREA" in _failed_ids(result)


def test_sheet_fit_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["module_max_mm"] = 2600.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_sheet_spacing_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["sheet_spacing_mm"] = 1.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_SPACING_RANGE" in _failed_ids(result)


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "BOOTH_SIZE",
        "AISLE_CLEARANCE",
        "STRUCTURE_STABILITY",
        "CONNECTOR_LOAD",
        "FIRE_RATING",
        "LIGHTBOX_POWER",
        "LIGHTBOX_HEAT",
        "PLATFORM_LOAD",
        "PLATFORM_DEFLECTION",
        "REUSE_MODULE",
        "ACRYLIC_THICKNESS",
        "PRINT_AREA",
        "SHEET_FIT",
        "SHEET_SPACING_RANGE",
    } <= evaluated
    assert all(check["status"] == "PASS" for check in result.evidence["checks"] if check["kind"] == "rule")


def test_nesting_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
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
                if dx > 0 and dy > 0:
                    assert max(dx, dy) >= spacing - 1e-6


def test_dxf_layers_and_entities(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "E1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    assert len(cut_entities) >= len(ExhibitionProcessEngine().process(design)[0].parts)
    circles = list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))
    assert len(circles) == len(ExhibitionProcessEngine().process(design)[0].holes)


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "展位与结构示意" in headings
    assert "单件清单（BOM）" in headings
    assert "结构与物理校核" in headings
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
