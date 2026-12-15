"""标识/亚克力垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.signage import get_vertical
from verticals.signage.generator import CATEGORIES, design_passes, generate_specs
from verticals.signage.process import SignageProcessEngine, develop

SAMPLE = Path(__file__).parents[1] / "verticals" / "signage" / "samples" / "lightbox.json"
SEED = 20261218


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"signage-{key}-001.json"]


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
    assert registry.validate(parse_ref(vertical.input_contract), design) == []


def test_flat_development_follows_bend_allowance() -> None:
    design = _spec("acrylic_stand")
    radius = 2.0 * 3.0
    deduction = 2 * (radius + 3.0) - (3.141592653589793 / 2) * (radius + 0.5 * 3.0)
    items = SignageProcessEngine().process(design)
    item = items[0]
    expected_width = item.width + sum(bend.height - bend.deduction for bend in item.bends if bend.edge in ("left", "right"))
    expected_height = item.height + sum(bend.height - bend.deduction for bend in item.bends if bend.edge in ("top", "bottom"))
    assert item.flat_width == pytest.approx(expected_width)
    assert item.flat_height == pytest.approx(expected_height)
    for bend in item.bends:
        assert bend.deduction == pytest.approx(deduction)
    assert develop(item.width, item.height, [(b.edge, b.height, b.angle) for b in item.bends], item.radius, item.material.thickness) == pytest.approx(
        (item.flat_width, item.flat_height)
    )


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_min_text_height_rule(tmp_path: Path, design: dict) -> None:
    item = design["items"][0]
    item["text_height_mm"] = 10
    item["stroke_width_mm"] = 6
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "MIN_TEXT_HEIGHT" in _failed_ids(result)


def test_engrave_depth_rule(tmp_path: Path, design: dict) -> None:
    design = _spec("wayfinding")
    item = design["items"][0]
    item["engrave_depth_mm"] = design["materials"][0]["thickness"]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "ENGRAVE_DEPTH_LIMIT" in _failed_ids(result)


def test_bend_radius_rule(tmp_path: Path) -> None:
    design = _spec("acrylic_stand")
    design["items"][0]["bend_radius_mm"] = 0.5 * design["materials"][0]["thickness"]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BEND_RADIUS_MIN" in _failed_ids(result)


def test_hole_edge_distance_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["holes"] = [{"id": "H1", "x_mm": 4, "y_mm": 60, "diameter_mm": 8}]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HOLE_EDGE_DISTANCE" in _failed_ids(result)


def test_led_channel_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["led"]["channel_depth_mm"] = 3
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "LED_CHANNEL_SIZE" in _failed_ids(result)


def test_thickness_standard_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["thickness"] = 4
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "THICKNESS_STANDARD" in _failed_ids(result)


def test_quote_conservation_and_hours(tmp_path: Path) -> None:
    design = _spec("acrylic_stand")
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"BEND", "GLUE", "CUT", "SETUP"} <= ids
    assert quote["process_hours"]["bend"] > 0
    assert quote["process_hours"]["total"] == pytest.approx(
        quote["process_hours"]["cut"]
        + quote["process_hours"]["engrave"]
        + quote["process_hours"]["bend"]
        + quote["process_hours"]["led"]
        + quote["process_hours"]["glue"],
        abs=1e-3,
    )


def test_nesting_keeps_spacing(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    nesting = json.loads((tmp_path / "out" / "nesting.json").read_text(encoding="utf-8"))
    spacing = nesting["spacing_mm"]
    for sheet in nesting["sheets"]:
        placements = sheet["placements"]
        for i, a in enumerate(placements):
            for b in placements[i + 1 :]:
                dx = max(a["x_mm"] - (b["x_mm"] + b["length_mm"]), b["x_mm"] - (a["x_mm"] + a["length_mm"]), 0.0)
                dy = max(a["y_mm"] - (b["y_mm"] + b["width_mm"]), b["y_mm"] - (a["y_mm"] + a["width_mm"]), 0.0)
                assert max(dx, dy) >= spacing - 1e-6


def test_dxf_layers_and_entities(tmp_path: Path) -> None:
    design = _spec("door_plate")
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "ENGRAVE", "HOLES", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE", "TEXT"} <= types


def test_word_document_has_sections_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "单件清单（BOM）" in headings
    assert "成本拆分" in headings
    assert "产品概览" in headings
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
        label = design["items"][0]["category"]
        counts[label] = counts.get(label, 0) + 1
    assert len(counts) == len(CATEGORIES)
    assert set(counts.values()) == {5}
