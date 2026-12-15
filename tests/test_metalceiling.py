"""金属吊顶/墙面垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.metalceiling import get_vertical
from verticals.metalceiling.generator import CATEGORIES, design_passes, generate_specs
from verticals.metalceiling.process import MetalCeilingProcessEngine, develop

SAMPLE = Path(__file__).parents[1] / "verticals" / "metalceiling" / "samples" / "solid-panel.json"
SEED = 20261219


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"metalceiling-{key}-001.json"]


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


def test_flat_development_follows_bend_allowance(design: dict) -> None:
    item = MetalCeilingProcessEngine().process(design)[0]
    radius, thickness = item.radius, item.thickness
    allowance = (math.pi / 2) * (radius + 0.44 * thickness)
    deduction = 2 * (radius + thickness) - allowance
    expected_width = item.width + sum(bend.height - deduction for bend in item.bends if bend.edge in ("left", "right"))
    expected_height = item.height + sum(bend.height - deduction for bend in item.bends if bend.edge in ("top", "bottom"))
    assert item.flat_width == pytest.approx(expected_width)
    assert item.flat_height == pytest.approx(expected_height)
    assert develop(item.width, item.height, [(b.edge, b.height, b.angle) for b in item.bends], radius, thickness) == pytest.approx(
        (item.flat_width, item.flat_height)
    )


def test_perforation_holes_match_pattern() -> None:
    design = _spec("aluminum_grille")
    item = MetalCeilingProcessEngine().process(design)[0]
    assert item.perforation is not None
    assert len(item.holes) == item.perforation.rows * item.perforation.cols
    assert all(hole.kind == "perforation" for hole in item.holes)


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_thickness_standard_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["thickness"] = 2.2
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "THICKNESS_STANDARD" in _failed_ids(result)


def test_flange_height_rule(tmp_path: Path) -> None:
    design = _spec("honeycomb_panel")
    design["materials"][0]["thickness"] = 20.0
    design["items"][0]["bends"][0]["height_mm"] = 29
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FLANGE_HEIGHT" in _failed_ids(result)


def test_bend_radius_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["bend_radius_mm"] = 1.0
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BEND_RADIUS_MIN" in _failed_ids(result)


def test_hole_edge_margin_rule(tmp_path: Path) -> None:
    design = _spec("access_panel")
    design["items"][0]["holes"][0]["x_mm"] = 4
    design["items"][0]["holes"][0]["diameter_mm"] = 8
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HOLE_EDGE_MARGIN" in _failed_ids(result)


def test_panel_gap_rule(tmp_path: Path, design: dict) -> None:
    design["process"]["panel_gap_mm"] = 20
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PANEL_GAP_RANGE" in _failed_ids(result)


def test_keel_spacing_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["keel_spacing_mm"] = 900
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "KEEL_SPACING_MAX" in _failed_ids(result)


def test_coating_match_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0].update({"kind": "acp", "thickness": 3.0, "price_per_m2": 180.0, "density_kg_m3": 1450.0})
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "COATING_MATCH" in _failed_ids(result)


def test_access_panel_size_rule(tmp_path: Path) -> None:
    design = _spec("access_panel")
    design["items"][0]["width_mm"] = 900
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ACCESS_PANEL_SIZE" in _failed_ids(result)


def test_perforation_ratio_rule(tmp_path: Path) -> None:
    design = _spec("aluminum_grille")
    design["items"][0].update({"width_mm": 300, "height_mm": 300})
    design["items"][0]["perforation"] = {"rows": 10, "cols": 10, "diameter_mm": 25, "margin_mm": 20}
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PERFORATION_RATIO" in _failed_ids(result)


def test_quote_conservation_and_lines(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"CUT", "BEND", "WELD", "COAT", "KEEL", "HANGER", "SETUP"} <= ids
    hours = quote["process_hours"]
    assert hours["total"] == pytest.approx(hours["cut"] + hours["bend"] + hours["punch"] + hours["weld"] + hours["coat"], abs=1e-3)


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
    design = _spec("aluminum_grille")
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "BEND", "HOLES", "LABEL"} <= layers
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
