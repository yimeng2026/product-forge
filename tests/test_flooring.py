"""地板/木饰面垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.flooring import get_vertical
from verticals.flooring.generator import CATEGORIES, design_passes, generate_specs
from verticals.flooring.model import piece_count
from verticals.flooring.process import FlooringProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "flooring" / "samples" / "living-room.json"
SEED = 20261221


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"flooring-{key}-001.json"]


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
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_piece_counts_and_waste(design: dict) -> None:
    p1, p2, p3, p4 = FlooringProcessEngine().process(design)
    assert piece_count(6.2, 1.22 * 0.18, 0.05) == (29, 31)
    assert (p1.pieces, p1.order_pieces) == (29, 31)
    assert (p2.pieces, p2.order_pieces) == (43, 48)
    assert (p3.pieces, p3.order_pieces) == (10, 11)
    assert (p4.pieces, p4.order_pieces) == (6, 7)
    assert p1.order_area_m2 == pytest.approx(31 * 1.22 * 0.18)
    assert p2.order_area_m2 == pytest.approx(48 * 0.75 * 0.15)
    for item in (p1, p2, p3, p4):
        assert all(part.quantity == item.order_pieces for part in item.parts)


def test_processing_lengths_accumulate(design: dict) -> None:
    p1, p2, p3, p4 = FlooringProcessEngine().process(design)
    assert p2.groove_length_mm == pytest.approx(2 * 750.0 * 48)
    assert p2.cut_length_mm == pytest.approx(2 * (750.0 + 150.0) * 48)
    assert p2.chamfer_length_mm == pytest.approx(2 * (750.0 + 150.0) * 48)
    assert p2.edge_band_length_mm == 0
    assert p3.edge_band_length_mm == pytest.approx(2 * (2400.0 + 100.0) * 11)
    assert p1.groove_length_mm == pytest.approx(2 * (1220.0 + 180.0) * 31)
    assert p1.uv_area_m2 == 0
    assert p2.uv_area_m2 == pytest.approx(p2.order_area_m2)
    assert p4.weight_kg == pytest.approx(p4.order_area_m2 * 0.018 * 700.0)


def test_groove_rule(tmp_path: Path) -> None:
    design = _spec("herringbone")
    design["items"][0]["tongue_thickness_mm"] = 1.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "TONGUE_GROOVE" in _failed_ids(result)


def test_floor_thickness_rule(tmp_path: Path) -> None:
    design = _spec("spc_floor")
    design["materials"][0]["thickness"] = 10.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FLOOR_THICKNESS" in _failed_ids(result)


def test_moisture_rule(tmp_path: Path) -> None:
    design = _spec("spc_floor")
    design["materials"][0]["moisture_pct"] = 13.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "MOISTURE_CONTENT" in _failed_ids(result)


def test_wear_layer_rule(tmp_path: Path) -> None:
    design = _spec("spc_floor")
    design["materials"][0]["wear_class"] = "AC4"
    design["materials"][0]["wear_layer_mm"] = 0.2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WEAR_LAYER" in _failed_ids(result)


def test_dimension_tolerance_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["length_tolerance_mm"] = 1.2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DIMENSION_TOLERANCE" in _failed_ids(result)


def test_installation_waste_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["waste_rate"] = 0.02
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "INSTALLATION_WASTE" in _failed_ids(result)


def test_pattern_alignment_rule(tmp_path: Path) -> None:
    design = _spec("chevron")
    design["items"][0]["pattern_angle_deg"] = 30.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PATTERN_ALIGNMENT" in _failed_ids(result)


def test_stair_nosing_rule(tmp_path: Path) -> None:
    design = _spec("stair_tread")
    design["items"][0]["nosing_mm"] = 10.0
    design["items"][0]["anti_slip_grooves"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "STAIR_NOSING" in _failed_ids(result)


def test_skirting_height_rule(tmp_path: Path) -> None:
    design = _spec("skirting")
    design["items"][0]["plank_width_mm"] = 40.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SKIRTING_HEIGHT" in _failed_ids(result)


def test_edge_trim_width_rule(tmp_path: Path) -> None:
    design = _spec("edge_trim")
    design["items"][0]["plank_width_mm"] = 80.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_TRIM_WIDTH" in _failed_ids(result)


def test_sheet_fit_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["plank_length_mm"] = 2600.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_process_range_rules(tmp_path: Path, design: dict) -> None:
    design["process"]["edge_band_thickness_mm"] = 0.2
    design["process"]["sheet_spacing_mm"] = 25.0
    design["process"]["saw_kerf_mm"] = 8.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert {"EDGE_BAND_SPEC", "SHEET_SPACING_RANGE", "SAW_KERF_RANGE"} <= failed


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "FLOOR_THICKNESS",
        "TONGUE_GROOVE",
        "MOISTURE_CONTENT",
        "WEAR_LAYER",
        "DIMENSION_TOLERANCE",
        "INSTALLATION_WASTE",
        "PATTERN_ALIGNMENT",
        "STAIR_NOSING",
        "SKIRTING_HEIGHT",
        "EDGE_TRIM_WIDTH",
        "SHEET_FIT",
        "EDGE_BAND_SPEC",
        "SHEET_SPACING_RANGE",
        "SAW_KERF_RANGE",
    } <= evaluated


def test_quote_conservation_and_lines(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(
        quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01
    )
    ids = {line["id"] for line in quote["lines"]}
    assert any(line_id.startswith("MATERIAL-") for line_id in ids)
    assert {"UNDERLAY", "GLUE", "SKIRTING", "TRANSITION", "CUT", "GROOVE", "EDGE-BAND", "UV", "CHAMFER", "ASSEMBLY", "SETUP"} <= ids
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["groove"] + hours["edge_band"] + hours["uv"] + hours["chamfer"] + hours["assembly"], abs=1e-3
    )
    assert len(quote["materials"]) == 4
    assert sum(row["order_pieces"] for row in quote["items"]) == 31 + 48 + 11 + 7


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
    document = ezdxf.readfile(str(tmp_path / "out" / "P2.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "GROOVE", "EDGE", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "LINE", "TEXT"} <= types
    assert len(list(document.modelspace().query('POLYLINE[layer=="CUT"]'))) >= 1
    assert len(list(document.modelspace().query('LINE[layer=="GROOVE"]'))) == 2
    assert len(list(document.modelspace().query('LINE[layer=="EDGE"]'))) >= 4
    assert len(list(document.modelspace().query('TEXT[layer=="LABEL"]'))) >= 2


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "铺装与拼花" in headings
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
    specs = generate_specs(50, 20261221)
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
    first = json.dumps(generate_specs(20, 20261221), ensure_ascii=False, sort_keys=True)
    second = json.dumps(generate_specs(20, 20261221), ensure_ascii=False, sort_keys=True)
    assert first == second
