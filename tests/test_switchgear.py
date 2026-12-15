"""电气成套/配电柜垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.switchgear import get_vertical
from verticals.switchgear.generator import CATEGORIES, design_passes, generate_specs
from verticals.switchgear.model import COPPER_DENSITY_KG_MM3, HEAT_TRANSFER_W_M2K
from verticals.switchgear.process import SwitchgearProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "switchgear" / "samples" / "power-cabinet.json"
SEED = 20261220


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"switchgear-{key}-001.json"]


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


def test_cabinet_parts_and_bend_length(design: dict) -> None:
    item = SwitchgearProcessEngine().process(design)[0]
    assert item.structure == "cabinet"
    roles = [part.role for part in item.parts]
    assert roles == ["前门", "后背板", "左侧板", "右侧板", "顶板", "底板", "安装板"]
    assert len(item.components) >= 3
    assert item.component_count == sum(component.quantity for component in item.components)
    assert item.bend_length_mm == pytest.approx(sum(part.bend_length_mm for part in item.parts))
    assert item.flat_area_m2 == pytest.approx(sum(part.area_m2 for part in item.parts))
    expected_paint = 2 * item.flat_area_m2 if item.finish == "powder" else 0.0
    assert item.paint_area_m2 == pytest.approx(expected_paint)


def test_busbar_weight_and_temp_rise_are_physical(design: dict) -> None:
    item = SwitchgearProcessEngine().process(design)[0]
    busbar = item.busbar
    expected_weight = busbar.area_mm2 * busbar.length * busbar.phases * COPPER_DENSITY_KG_MM3
    assert busbar.weight_kg == pytest.approx(expected_weight)
    loss = busbar.phases * busbar.current**2 * (0.0175 * busbar.length / 1000.0 / busbar.area_mm2)
    assert busbar.loss_w == pytest.approx(loss)
    assert busbar.temp_rise_k == pytest.approx(loss / (HEAT_TRANSFER_W_M2K * busbar.surface_m2))
    assert item.weight_kg == pytest.approx(item.panel_weight_kg + busbar.weight_kg)


def test_busbar_current_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["busbar"]["width_mm"] = 20
    design["items"][0]["busbar"]["thickness_mm"] = 3
    design["items"][0]["busbar"]["current_a"] = 630
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BUSBAR_CURRENT" in _failed_ids(result)


def test_clearance_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["clearance_mm"] = 2
    design["items"][0]["creepage_mm"] = 4
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ELECTRICAL_CLEARANCE" in _failed_ids(result)


def test_plate_thickness_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["thickness"] = 1.2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CABINET_PLATE_THICKNESS" in _failed_ids(result)


def test_ip_rating_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["ip_rating"] = "IP21"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "IP_RATING" in _failed_ids(result)


def test_door_gap_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["ip_rating"] = "IP54"
    design["items"][0]["gasket"] = True
    design["process"]["door_gap_mm"] = 3.5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "IP_RATING" in _failed_ids(result)


def test_thermal_load_rule(tmp_path: Path) -> None:
    design = _spec("metering_cabinet")
    design["items"][0]["components"].append({"id": "C99", "name": "变频器", "kind": "vfd", "quantity": 5})
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "THERMAL_LOAD" in _failed_ids(result)


def test_grounding_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["pe_busbar_mm2"] = 10
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "GROUNDING" in _failed_ids(result)


def test_busbar_support_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["busbar_support_count"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BUSBAR_SUPPORT" in _failed_ids(result)


def test_surface_treatment_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["kind"] = "ss304"
    design["materials"][0]["finish"] = "powder"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "SURFACE_TREATMENT" in _failed_ids(result)


def test_bend_radius_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["bend_radius_mm"] = 0.4
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BEND_RADIUS" in _failed_ids(result)


def test_process_range_rules(tmp_path: Path, design: dict) -> None:
    design["process"]["sheet_spacing_mm"] = 1.0
    design["process"]["laser_kerf_mm"] = 1.2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    failed = _failed_ids(result)
    assert "SHEET_SPACING_RANGE" in failed
    assert "LASER_KERF_RANGE" in failed


def test_cabinet_size_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 1500
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CABINET_SIZE_LIMIT" in _failed_ids(result)


def test_all_rules_are_evaluated(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    evaluated = {check["id"] for check in result.evidence["checks"] if check["kind"] == "rule"}
    assert {
        "CABINET_PLATE_THICKNESS",
        "CABINET_SIZE_LIMIT",
        "IP_RATING",
        "BUSBAR_CURRENT",
        "ELECTRICAL_CLEARANCE",
        "COMPONENT_SPACING",
        "DOOR_CUTOUT",
        "THERMAL_LOAD",
        "GROUNDING",
        "BUSBAR_SUPPORT",
        "SURFACE_TREATMENT",
        "BEND_RADIUS",
        "SHEET_SPACING_RANGE",
        "LASER_KERF_RANGE",
    } <= evaluated


def test_quote_conservation_and_lines(tmp_path: Path) -> None:
    design = _spec("control_cabinet")
    design["materials"][0]["kind"] = "spcc"
    design["materials"][0]["thickness"] = 2.0
    design["materials"][0]["finish"] = "powder"
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "BEND", "WELD", "PAINT", "ASSEMBLY", "WIRING", "SETUP", "BUSBAR", "CABLE"} <= ids
    assert any(line_id.startswith("COMPONENT-") for line_id in ids)
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(
        hours["cut"] + hours["bend"] + hours["weld"] + hours["paint"] + hours["assembly"] + hours["wiring"], abs=1e-3
    )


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
    assert {"CUT", "BEND", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types
    cut_entities = list(document.modelspace().query('POLYLINE[layer=="CUT"]'))
    assert len(cut_entities) >= len(SwitchgearProcessEngine().process(design)[0].parts)


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "电气与热设计校核" in headings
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
