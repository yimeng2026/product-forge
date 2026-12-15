"""铝型材/门窗垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.aluminum import get_vertical
from verticals.aluminum.generator import CATEGORIES, design_passes, generate_specs, summarize_design
from verticals.aluminum.process import AluminumProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "aluminum" / "samples" / "casement-window.json"
CURTAIN = Path(__file__).parents[1] / "verticals" / "aluminum" / "samples" / "curtain-wall.json"
SILL = Path(__file__).parents[1] / "verticals" / "aluminum" / "samples" / "sill-board.json"
SEED = 20261223


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _curtain() -> dict:
    return json.loads(CURTAIN.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"aluminum-{key}-001.json"]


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


def test_all_sample_files_match_contract() -> None:
    registry = ContractRegistry.with_core_contracts()
    vertical = get_vertical()
    registry.add_directory(vertical.contract_directory)
    for path in (SAMPLE, CURTAIN, SILL):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert registry.validate(parse_ref(vertical.input_contract), data) == []


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_profile_cut_lengths_and_weight(design: dict) -> None:
    item = AluminumProcessEngine().process(design)[0]
    cuts = {cut.purpose: cut for cut in item.profile_cuts}
    assert cuts["外框横料"].length == pytest.approx(930.0)
    assert cuts["外框横料"].angle == 45
    assert cuts["外框横料"].quantity == 2
    assert cuts["外框竖料"].length == pytest.approx(730.0)
    assert cuts["中梃"].angle == 90
    assert cuts["开启扇横料"].length == pytest.approx(395.0)
    assert cuts["开启扇竖料"].length == pytest.approx(590.0)
    assert item.profile_length_m == pytest.approx(
        sum(cut.length * cut.quantity for cut in item.profile_cuts) / 1000.0
    )
    assert item.profile_weight_kg == pytest.approx(
        sum(cut.total_length_m * cut.weight_per_m for cut in item.profile_cuts)
    )
    assert item.weight_kg == pytest.approx(item.profile_weight_kg + item.glass_weight_kg)


def test_glass_area_and_drainage_holes(design: dict) -> None:
    item = AluminumProcessEngine().process(design)[0]
    assert item.pane_count == 2
    assert item.glass_area_m2 == pytest.approx(sum(pane.area_m2 for pane in item.panes))
    assert item.glass_area_m2 == pytest.approx(2 * 311.0 * 506.0 / 1_000_000.0)
    assert item.drain_units == 2
    assert item.drain_holes_per_unit == 2
    assert item.drain_hole_count == 4
    assert item.drain_spacing == pytest.approx(395.0)
    assert item.required_corner_cleats == 12
    assert item.mitered_frames == 3


def test_window_wind_pressure_and_glass_thickness(design: dict) -> None:
    item = AluminumProcessEngine().process(design)[0]
    assert item.wind_pressure_kpa == pytest.approx(1.5 * 0.8 * 1.0 * 0.42)
    assert item.profile_deflection == pytest.approx(
        5 * (item.wind_pressure_kpa / 1000.0) * item.tributary_width * item.profile_span**4
        / (384 * 70000 * item.profile.inertia)
    )
    assert item.required_glass_thickness == pytest.approx(5.0)


def test_quote_conservation_and_lines(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(
        quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01
    )
    ids = {line["id"] for line in quote["lines"]}
    assert "CORNER-CLEAT" in ids
    assert "CUT" in ids and "DRILL" in ids and "CRIMP" in ids
    assert "ASSEMBLY" in ids and "HARDWARE-INSTALL" in ids and "SETUP" in ids
    assert any(line_id.startswith("PROFILE-") for line_id in ids)
    assert any(line_id.startswith("MATERIAL-") for line_id in ids)
    assert any(line_id.startswith("HARDWARE-") for line_id in ids)
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["drill"] + hours["crimp"] + hours["assembly"] + hours["hardware"], abs=1e-3
    )
    assert quote["totals"]["profile_weight_kg"] > 0
    assert quote["totals"]["glass_area_m2"] > 0


def test_nesting_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    assert spacing >= 2.0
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


def test_cutlist_csv_has_profile_and_glass_rows(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    text = (tmp_path / "out" / "cutlist.csv").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines[0].startswith("行类型")
    assert any(line.startswith("型材,P1,平开窗,外框横料") for line in lines)
    assert any(line.startswith("玻璃,P1,平开窗") for line in lines)
    assert any("开启扇玻璃" in line for line in lines)
    assert any("45" in line and "90" in line for line in lines)


def test_dxf_layers_and_entities(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types
    item = AluminumProcessEngine().process(design)[0]
    assert len(list(document.modelspace().query('POLYLINE[layer=="CUT"]'))) >= item.pane_count
    assert len(list(document.modelspace().query('CIRCLE[layer=="HOLES"]'))) == len(item.holes)


def test_word_document_has_elevation_and_node_sections(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    for title in ("产品概览", "立面示意", "节点示意", "单件清单（BOM）", "型材切割清单", "抗风压与物理性能", "成本拆分", "DXF 文件清单"):
        assert title in headings
    assert len(document.tables) >= 6
    assert len([rel for rel in document.part.rels.values() if "image" in rel.reltype]) >= 2


def test_evidence_records_docx_sha(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    artifacts = {artifact["name"]: artifact for artifact in result.evidence["artifacts"]}
    from core.hashing import sha256_bytes

    assert artifacts["product.docx"]["sha256"] == sha256_bytes((tmp_path / "out" / "product.docx").read_bytes())


def test_sill_board_sample_passes(tmp_path: Path) -> None:
    result = _run(tmp_path, json.loads(SILL.read_text(encoding="utf-8")))
    assert result.verdict == "PASS"


def test_curtain_wall_sample_passes(tmp_path: Path) -> None:
    result = _run(tmp_path, _curtain())
    assert result.verdict == "PASS"


def test_profile_wall_thickness_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["wall_thickness_mm"] = 1.2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PROFILE_WALL_THICKNESS" in _failed_ids(result)


def test_wind_pressure_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0].update(
        {"id": "60-6063-T5-1.4", "series": "60", "wall_thickness_mm": 1.4, "weight_per_m_kg": 0.95, "inertia_mm4": 320000.0}
    )
    design["items"][0].update(
        {"material": "60-6063-T5-1.4", "width_mm": 2400.0, "height_mm": 2400.0, "columns": 2, "rows": 2, "sash_count": 2}
    )
    design["wind"] = {"basic_wind_pressure_kn_m2": 0.9, "height_m": 100.0}
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WIND_PRESSURE" in _failed_ids(result)


def test_water_tightness_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["water_tightness_grade"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WATER_TIGHTNESS" in _failed_ids(result)


def test_air_tightness_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["air_tightness_grade"] = 2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "AIR_TIGHTNESS" in _failed_ids(result)


def test_glass_thickness_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][1]["pane_thickness_mm"] = 4.0
    design["materials"][1]["build"] = "4+12A+4"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "GLASS_THICKNESS" in _failed_ids(result)


def test_glass_safety_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["sill_height_mm"] = 300.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "GLASS_SAFETY" in _failed_ids(result)


def test_sash_size_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 1800.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SASH_SIZE" in _failed_ids(result)


def test_hardware_config_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["hardware"][0]["quantity"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HARDWARE_CONFIG" in _failed_ids(result)


def test_corner_crimp_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["corner_cleats"] = 4
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CORNER_CRIMP" in _failed_ids(result)


def test_drainage_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["drain_holes_per_unit"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DRAINAGE" in _failed_ids(result)


def test_mullion_spacing_rule(tmp_path: Path) -> None:
    design = _curtain()
    design["items"][0].update({"width_mm": 4000.0, "columns": 1})
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "MULLION_SPACING" in _failed_ids(result)


def test_sheet_fit_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0].update({"width_mm": 4000.0, "columns": 1, "rows": 1, "sash_count": 1})
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHEET_FIT" in _failed_ids(result)


def test_process_range_rules(tmp_path: Path, design: dict) -> None:
    design["process"]["sheet_spacing_mm"] = 1.0
    design["process"]["saw_kerf_mm"] = 1.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "SHEET_SPACING_RANGE" in failed
    assert "SAW_KERF_RANGE" in failed


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "PROFILE_WALL_THICKNESS",
        "WIND_PRESSURE",
        "WATER_TIGHTNESS",
        "AIR_TIGHTNESS",
        "GLASS_THICKNESS",
        "GLASS_SAFETY",
        "SASH_SIZE",
        "HARDWARE_CONFIG",
        "CORNER_CRIMP",
        "DRAINAGE",
        "MULLION_SPACING",
        "SHEET_FIT",
        "SHEET_SPACING_RANGE",
        "SAW_KERF_RANGE",
    } <= evaluated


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
    assert [name for name, _ in first] == [name for name, _ in second]
    assert [json.dumps(design, ensure_ascii=False, sort_keys=True) for _, design in first] == [
        json.dumps(design, ensure_ascii=False, sort_keys=True) for _, design in second
    ]


def test_summarize_design_returns_chinese_category_and_size(design: dict) -> None:
    summary = summarize_design(design, "x")
    assert summary == {"category": "平开窗", "size": "950×750"}
