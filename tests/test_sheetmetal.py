"""钣金垂直：展开几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.sheetmetal import get_vertical
from verticals.sheetmetal.generator import CATEGORIES, design_passes, generate_specs
from verticals.sheetmetal.model import K_FACTOR
from verticals.sheetmetal.process import SheetMetalProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "sheetmetal" / "samples" / "cabinet.json"
SEED = 2026121601


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _run(tmp_path: Path, design: dict) -> "object":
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
    issues = registry.validate(parse_ref(vertical.input_contract), design)
    assert issues == []


def test_develop_matches_bend_formula(design: dict) -> None:
    parts = SheetMetalProcessEngine().process(design)
    for part in parts:
        expected_width = part.width + sum(
            bend.height - (2 * (part.radius + part.thickness) - math.radians(bend.angle) * (part.radius + K_FACTOR * part.thickness))
            for bend in part.bends
            if bend.edge in ("left", "right")
        )
        assert part.flat_width == pytest.approx(expected_width, rel=0, abs=1e-6)


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html"):
        assert (tmp_path / "out" / name).is_file()


def test_bend_radius_rule(tmp_path: Path, design: dict) -> None:
    for part in design["parts"]:
        part["bend_radius_mm"] = 0.5
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BEND_RADIUS_MIN" in _failed_ids(result)


def test_hole_edge_distance_rule(tmp_path: Path, design: dict) -> None:
    part = design["parts"][0]
    part["holes"] = [{"id": "H1", "x_mm": part["width_mm"] / 2, "y_mm": 4.0, "shape": "round", "diameter_mm": 6.0}]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HOLE_EDGE_DISTANCE" in _failed_ids(result)


def test_flange_height_rule(tmp_path: Path, design: dict) -> None:
    material = design["materials"][0]
    thickness = material["thickness"]
    radius = material.get("bend_radius_factor", 1.0) * thickness
    too_short = radius + 1.5 * thickness
    for part in design["parts"]:
        for bend in part["bends"]:
            bend["height_mm"] = too_short
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FLANGE_HEIGHT_MIN" in _failed_ids(result)


def test_grade_thickness_rule(tmp_path: Path, design: dict) -> None:
    for part in design["parts"]:
        part["material"] = "SGCC-3.5"
        part.pop("bend_radius_mm", None)
    design["materials"] = [
        {
            "id": "SGCC-3.5",
            "name": "SGCC 钢板",
            "grade": "SGCC",
            "thickness": 3.5,
            "sheet": {"length": 2500, "width": 1250},
            "price_per_kg": 7.1,
            "bend_radius_factor": 1.0,
        }
    ]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "GRADE_THICKNESS_RANGE" in _failed_ids(result)


def test_finish_match_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["grade"] = "SGCC"
    for part in design["parts"]:
        part["finish"] = "anodized"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FINISH_MATCH" in _failed_ids(result)


def test_bend_to_hole_rule(tmp_path: Path, design: dict) -> None:
    part = design["parts"][0]
    bend = next(b for b in part["bends"] if b["edge"] == "left")
    thickness = design["materials"][0]["thickness"]
    radius = part["bend_radius_mm"] / 2
    x = 1.6 * thickness + radius
    part["holes"] = [{"id": "H1", "x_mm": x, "y_mm": part["height_mm"] / 2, "shape": "round", "diameter_mm": 2 * radius}]
    assert bend["height_mm"] > 10
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BEND_TO_HOLE_MIN" in _failed_ids(result)


def test_quote_conservation_and_material(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    material_kg = sum(row["weight_kg"] for row in quote["materials"])
    parts_kg = sum(row["weight_kg"] * row["quantity"] for row in quote["parts"])
    assert material_kg >= parts_kg
    assert result.evidence["verdict"] == "PASS"


def test_nesting_has_no_overlap_and_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    for sheet in nesting["sheets"]:
        placements = sheet["placements"]
        for i in range(len(placements)):
            a = placements[i]
            for j in range(i + 1, len(placements)):
                b = placements[j]
                dx = max(a["x_mm"] - (b["x_mm"] + b["length_mm"]), b["x_mm"] - (a["x_mm"] + a["length_mm"]), 0.0)
                dy = max(a["y_mm"] - (b["y_mm"] + b["width_mm"]), b["y_mm"] - (a["y_mm"] + a["width_mm"]), 0.0)
                assert max(dx, dy) >= spacing - 1e-6


def test_dxf_layers_and_entities(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    auditor = document.audit()
    assert not auditor.errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "BEND", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "LINE"} <= types


def test_word_document_has_sections_tables_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "零件清单（BOM）" in headings
    assert "成本拆分" in headings
    assert len(document.tables) >= 4
    images = [rel for rel in document.part.rels.values() if "image" in rel.reltype]
    assert len(images) >= 2


def test_evidence_records_docx_sha(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    artifacts = {artifact["name"]: artifact for artifact in result.evidence["artifacts"]}
    assert "product.docx" in artifacts
    from core.hashing import sha256_bytes

    assert artifacts["product.docx"]["sha256"] == sha256_bytes((tmp_path / "out" / "product.docx").read_bytes())
    assert artifacts["product.docx"]["role"] == "document"


def test_generate_specs_cover_categories_and_pass() -> None:
    specs = generate_specs(50, SEED)
    assert len(specs) == 50
    counts: dict[str, int] = {}
    for _, design in specs:
        ok, reason = design_passes(design)
        assert ok, reason
        label = design["parts"][0]["category"]
        counts[label] = counts.get(label, 0) + 1
    assert len(counts) == len(CATEGORIES)
    assert set(counts.values()) == {5}
