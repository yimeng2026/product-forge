"""木门/定制门垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.wooddoor import get_vertical
from verticals.wooddoor.generator import CATEGORIES, design_passes, generate_specs
from verticals.wooddoor.process import WoodDoorProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "wooddoor" / "samples" / "swing-door.json"
SEED = 20261219


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"wooddoor-{key}-001.json"]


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


def test_frame_has_three_parts_and_edge_length(design: dict) -> None:
    frame = _spec("door_frame")
    items = WoodDoorProcessEngine().process(frame)
    item = items[0]
    assert len(item.parts) == 3
    assert {part.role for part in item.parts} == {"立梃", "上槛"}
    assert item.edge_length_mm == pytest.approx(sum(edge.length for edge in item.edges))
    assert item.flat_area_m2 == pytest.approx(sum(part.area_m2 for part in item.parts))
    assert item.hardware_sets == 0


def test_glass_door_opening_and_cut_length(design: dict) -> None:
    glass = _spec("glass_door")
    item = WoodDoorProcessEngine().process(glass)[0]
    assert item.glass is not None
    expected = 2 * (item.width + item.height) + 2 * (item.glass.width + item.glass.height)
    assert item.cut_length_mm == pytest.approx(expected)
    assert item.paint_area_m2 < 2 * item.flat_area_m2


def test_door_thickness_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["thickness"] = 38
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DOOR_THICKNESS_MATCH" in _failed_ids(result)


def test_door_gap_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["door_gap_mm"] = 6
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "DOOR_GAP_RANGE" in _failed_ids(result)


def test_hardware_hole_margin_rule(tmp_path: Path) -> None:
    design = _spec("door_frame")
    design["items"][0]["frame_width_mm"] = 8
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HARDWARE_HOLE_MARGIN" in _failed_ids(result)


def test_hinge_count_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["hinge_count"] = 1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HINGE_COUNT" in _failed_ids(result)


def test_edge_required_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["edge_sides"] = ["left"]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_REQUIRED" in _failed_ids(result)


def test_edge_band_spec_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["edge_band_mm"] = 0.1
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_BAND_SPEC" in _failed_ids(result)


def test_warp_limit_rule(tmp_path: Path) -> None:
    design = _spec("cabinet_door")
    design["items"][0]["height_mm"] = 2200
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "WARP_LIMIT" in _failed_ids(result)


def test_fire_core_rule(tmp_path: Path) -> None:
    design = _spec("fire_door")
    design["items"][0]["core"]["kind"] = "solid"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FIRE_CORE" in _failed_ids(result)


def test_glass_safety_rule(tmp_path: Path) -> None:
    design = _spec("glass_door")
    design["items"][0]["glass"]["thickness_mm"] = 5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "GLASS_SAFETY" in _failed_ids(result)


def test_louver_pitch_rule(tmp_path: Path) -> None:
    design = _spec("louver_door")
    design["items"][0]["louver"]["slot_pitch_mm"] = 20
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "LOUVER_PITCH" in _failed_ids(result)


def test_quote_conservation_and_lines(tmp_path: Path) -> None:
    design = _spec("swing_door")
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "EDGE", "PAINT", "HINGE", "LOCK", "ASSEMBLY", "SETUP"} <= ids
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(hours["cut"] + hours["cnc"] + hours["drill"] + hours["edge"] + hours["paint"] + hours["assembly"], abs=1e-3)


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


def test_dxf_layers_and_entities(tmp_path: Path) -> None:
    design = _spec("louver_door")
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "EDGE", "HOLES", "GROOVE", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "产品概览" in headings
    assert "单件清单（BOM）" in headings
    assert "成本拆分" in headings
    assert "DXF 文件清单" in headings
    assert len(document.tables) >= 4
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
        counts[design["items"][0]["category"]] = counts.get(design["items"][0]["category"], 0) + 1
    assert len(counts) == len(CATEGORIES)
    assert set(counts.values()) == {5}
