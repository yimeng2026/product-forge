"""实验室家具垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.labfurniture import get_vertical
from verticals.labfurniture.generator import CATEGORIES, design_passes, generate_specs
from verticals.labfurniture.model import worktop_capacity
from verticals.labfurniture.process import LabFurnitureProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "labfurniture" / "samples" / "fume-hood.json"
SEED = 20261220


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"labfurniture-{key}-001.json"]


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


def test_bench_parts_and_material_split() -> None:
    item = LabFurnitureProcessEngine().process(_spec("lab_bench"))[0]
    assert item.structure == "bench"
    assert [part.role for part in item.parts] == ["台面", "后挡水", "侧板", "侧板", "层板"]
    expected_worktop = sum(part.area_m2 for part in item.parts if part.material_id == item.worktop.id)
    assert item.worktop_area_m2 == pytest.approx(expected_worktop)
    assert item.worktop_area_m2 + item.body_area_m2 == pytest.approx(item.flat_area_m2)
    assert item.edge_length_mm == pytest.approx(sum(part.edge_length_mm for part in item.parts))
    assert len(item.utilities) >= 1
    assert all(hole.kind in ("water", "gas", "electric", "drain") for hole in item.utilities)


def test_cabinet_has_two_doors_and_hinges() -> None:
    item = LabFurnitureProcessEngine().process(_spec("glassware_cabinet"))[0]
    assert item.door_count == 2
    assert item.hinge_count == 4
    assert item.hardware_sets == item.hinge_count + item.handle_count
    assert sum(1 for hole in item.holes if hole.kind == "hinge") == 4


def test_face_and_duct_velocity_are_computed_from_airflow() -> None:
    item = LabFurnitureProcessEngine().process(_spec("fume_hood"))[0]
    airflow = item.airflow
    assert airflow is not None
    expected_face = (airflow.airflow_m3h / 3600.0) / (airflow.opening_width * airflow.opening_height / 1e6)
    assert item.face_velocity == pytest.approx(expected_face)
    duct_area = 3.141592653589793 * (airflow.duct_diameter / 1000.0) ** 2 / 4.0
    assert item.duct_velocity == pytest.approx((airflow.airflow_m3h / 3600.0) / duct_area)
    assert 0.4 <= item.face_velocity <= 0.6
    assert 8.0 <= item.duct_velocity <= 12.0


def test_worktop_medium_rule(tmp_path: Path) -> None:
    design = _spec("lab_bench")
    design["materials"][0]["kind"] = "phenolic"
    design["materials"][0]["thickness"] = 13.0
    design["items"][0]["medium"] = "acid"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WORKTOP_MEDIUM" in _failed_ids(result)


def test_worktop_load_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["load_kg_m2"] = 5000
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WORKTOP_LOAD" in _failed_ids(result)


def test_worktop_thickness_edge_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["edge_overhang_mm"] = 80
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WORKTOP_THICKNESS_EDGE" in _failed_ids(result)


def test_body_medium_rule(tmp_path: Path) -> None:
    design = _spec("chemical_cabinet")
    design["materials"][-1]["kind"] = "moisture_board"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BODY_MEDIUM" in _failed_ids(result)


def test_utility_holes_rule(tmp_path: Path) -> None:
    design = _spec("lab_bench")
    design["items"][0]["utilities"][0]["x_mm"] = 30
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "UTILITY_HOLES" in _failed_ids(result)


def test_face_velocity_rule(tmp_path: Path) -> None:
    design = _spec("fume_hood")
    design["items"][0]["airflow"]["airflow_m3h"] *= 2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FACE_VELOCITY" in _failed_ids(result)


def test_duct_velocity_rule(tmp_path: Path) -> None:
    design = _spec("fume_hood")
    design["items"][0]["airflow"]["duct_diameter_mm"] = 60
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DUCT_VELOCITY" in _failed_ids(result)


def test_sink_rule(tmp_path: Path) -> None:
    design = _spec("sink_table")
    design["items"][0]["sink"]["width_mm"] = design["items"][0]["width_mm"] - 120
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SINK_SPEC" in _failed_ids(result)


def test_shelf_load_rule(tmp_path: Path) -> None:
    design = _spec("reagent_shelf")
    design["items"][0]["shelf_load_kg"] = 80
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SHELF_LOAD" in _failed_ids(result)


def test_balance_table_rule(tmp_path: Path) -> None:
    design = _spec("balance_table")
    design["items"][0]["vibration_pad"] = False
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BALANCE_TABLE_SPEC" in _failed_ids(result)


def test_overall_size_rule(tmp_path: Path) -> None:
    design = _spec("lab_bench")
    design["items"][0]["width_mm"] = 2200
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "OVERALL_SIZE" in _failed_ids(result)


def test_edge_band_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["edge_band_mm"] = 5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_BAND_SPEC" in _failed_ids(result)


def test_process_range_rules(tmp_path: Path, design: dict) -> None:
    design["process"]["spacing_mm"] = 1.0
    design["process"]["saw_kerf_mm"] = 0.5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "SHEET_SPACING_RANGE" in failed
    assert "SAW_KERF_RANGE" in failed


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "WORKTOP_MEDIUM",
        "WORKTOP_LOAD",
        "WORKTOP_THICKNESS_EDGE",
        "BODY_MEDIUM",
        "UTILITY_HOLES",
        "FACE_VELOCITY",
        "DUCT_VELOCITY",
        "SINK_SPEC",
        "SHELF_LOAD",
        "BALANCE_TABLE_SPEC",
        "OVERALL_SIZE",
        "EDGE_BAND_SPEC",
        "SHEET_SPACING_RANGE",
        "SAW_KERF_RANGE",
    } <= evaluated


def test_quote_conservation_and_lines(tmp_path: Path) -> None:
    design = _spec("fume_hood")
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "CNC", "ASSEMBLY", "SETUP", "FAN", "DUCT"} <= ids
    assert any(line_id.startswith("MATERIAL-") for line_id in ids)
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["edge"] + hours["cnc"] + hours["weld"] + hours["assembly"], abs=1e-3
    )
    item = quote["items"][0]
    assert item["face_velocity_m_s"] == pytest.approx(0.4, abs=0.2)


def test_worktop_capacity_table() -> None:
    assert worktop_capacity("epoxy", 19) == pytest.approx(247)
    assert worktop_capacity("ceramic", 25) == pytest.approx(400)
    assert worktop_capacity("ss304", 1.5) == pytest.approx(250)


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
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "台面与排风校核" in headings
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
