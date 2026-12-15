"""石材/玻璃垂直：几何、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.stone import get_vertical
from verticals.stone.generator import CATEGORIES, design_passes, generate_specs
from verticals.stone.process import StoneProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "stone" / "samples" / "countertop.json"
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
    assert registry.validate(parse_ref(vertical.input_contract), design) == []


def test_area_and_weight_follow_geometry(design: dict) -> None:
    pieces = StoneProcessEngine().process(design)
    for piece in pieces:
        assert piece.area_m2 == pytest.approx(piece.width * piece.height / 1e6)
        assert piece.weight_kg == pytest.approx(piece.area_m2 * piece.material.thickness / 1000 * piece.material.density)
        assert piece.profiled_length_mm == pytest.approx(sum(piece.edge_lengths[edge] for edge in piece.profiled_edges))


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html"):
        assert (tmp_path / "out" / name).is_file()


def test_opening_edge_distance_rule(tmp_path: Path, design: dict) -> None:
    piece = design["pieces"][0]
    piece["cutouts"] = []
    piece["holes"] = [{"id": "H1", "x_mm": 60, "y_mm": 60, "diameter_mm": 35}]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "OPENING_EDGE_DISTANCE" in _failed_ids(result)


def test_opening_gap_rule(tmp_path: Path, design: dict) -> None:
    piece = design["pieces"][0]
    first = piece["cutouts"][0]
    width = piece["width_mm"]
    candidate = first["x_mm"] + first["width_mm"] + 30
    if candidate + 90 > width - 80:
        candidate = first["x_mm"] - 90 - 30
    assert candidate >= 80, "样例中放不下两个相距 30 mm 的开孔"
    piece["cutouts"].append(
        {
            "id": "K9",
            "kind": "socket",
            "x_mm": candidate,
            "y_mm": first["y_mm"],
            "width_mm": 90,
            "height_mm": 90,
        }
    )
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "OPENING_GAP_MIN" in _failed_ids(result)


def test_edge_profile_thickness_rule(tmp_path: Path, design: dict) -> None:
    piece = design["pieces"][0]
    piece["edge_profile"] = "ogee"
    piece["profiled_edges"] = ["L1"]
    design["materials"][0]["thickness"] = 20
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_PROFILE_THICKNESS" in _failed_ids(result)


def test_glass_profile_rule(tmp_path: Path, design: dict) -> None:
    piece = design["pieces"][0]
    piece["edge_profile"] = "ogee"
    piece["profiled_edges"] = ["L1"]
    design["materials"][0].update({"kind": "glass", "thickness": 20, "price_per_m2": 420})
    for other in design["pieces"][1:]:
        other["material"] = design["materials"][0]["id"]
        other["edge_profile"] = "polished"
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "EDGE_PROFILE_THICKNESS" in _failed_ids(result)


def test_chamfer_size_rule(tmp_path: Path, design: dict) -> None:
    piece = design["pieces"][0]
    design["materials"][0]["thickness"] = 20
    piece["chamfers"] = [{"id": "C1", "edge": "W1", "size_mm": 6}]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CHAMFER_SIZE" in _failed_ids(result)


def test_thickness_allowed_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["thickness"] = 25
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "THICKNESS_ALLOWED" in _failed_ids(result)


def test_hole_diameter_rule(tmp_path: Path, design: dict) -> None:
    piece = design["pieces"][0]
    piece["cutouts"] = []
    piece["holes"] = [{"id": "H1", "x_mm": 300, "y_mm": 300, "diameter_mm": 10}]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "HOLE_DIAMETER_MIN" in _failed_ids(result)


def test_quote_conservation_and_material(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    material_area = sum(row["area_m2"] for row in quote["materials"])
    piece_area = sum(row["area_m2"] * row["quantity"] for row in quote["pieces"])
    assert material_area >= piece_area
    edge_lines = [line for line in quote["lines"] if line["id"].startswith("EDGE-")]
    assert edge_lines, "磨边应作为独立计价项"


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
    assert {"CUT", "EDGE", "HOLE", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "CIRCLE"} <= types


def test_word_document_has_sections_tables_and_images(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = WordDocument(str(tmp_path / "out" / "product.docx"))
    headings = [paragraph.text for paragraph in document.paragraphs if paragraph.style.name.startswith("Heading")]
    assert "单件清单（BOM）" in headings
    assert "成本拆分" in headings
    assert len(document.tables) >= 4
    assert len([rel for rel in document.part.rels.values() if "image" in rel.reltype]) >= 2


def test_evidence_records_docx_sha(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    artifacts = {artifact["name"]: artifact for artifact in result.evidence["artifacts"]}
    assert "product.docx" in artifacts
    from core.hashing import sha256_bytes

    assert artifacts["product.docx"]["sha256"] == sha256_bytes((tmp_path / "out" / "product.docx").read_bytes())


def test_generate_specs_cover_categories_and_pass() -> None:
    specs = generate_specs(50, SEED)
    assert len(specs) == 50
    counts: dict[str, int] = {}
    for _, design in specs:
        ok, reason = design_passes(design)
        assert ok, reason
        label = design["pieces"][0]["category"]
        counts[label] = counts.get(label, 0) + 1
    assert len(counts) == len(CATEGORIES)
    assert set(counts.values()) == {5}
