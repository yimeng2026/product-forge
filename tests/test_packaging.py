"""包装/纸箱垂直：展开、规则、报价、排版、DXF、Word 与生成器。"""

from __future__ import annotations

import json
from pathlib import Path

import ezdxf
import pytest
from docx import Document as WordDocument

from core.contracts import ContractRegistry, parse_ref
from core.pipeline import run_vertical
from verticals.packaging import get_vertical
from verticals.packaging.generator import CATEGORIES, design_passes, generate_specs
from verticals.packaging.process import PackagingProcessEngine

SAMPLE = Path(__file__).parents[1] / "verticals" / "packaging" / "samples" / "carton.json"
SEED = 20261218


def _sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _spec(key: str) -> dict:
    return dict(generate_specs(10, SEED))[f"packaging-{key}-001.json"]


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


def test_blank_formulas_follow_category() -> None:
    carton = PackagingProcessEngine().process(_spec("carton"))[0]
    assert carton.blank_width == pytest.approx(2 * (carton.width + carton.depth) + carton.glue_tab)
    assert carton.blank_height == pytest.approx(carton.height + 2 * carton.flap)
    assert len(carton.creases) == 6
    assert carton.weight_kg == pytest.approx(carton.blank_area_m2 * carton.material.grammage / 1000)

    tray = PackagingProcessEngine().process(_spec("tray"))[0]
    assert tray.blank_width == pytest.approx(tray.width + 2 * tray.depth)
    assert tray.blank_height == pytest.approx(tray.height + 2 * tray.depth)
    assert len(tray.creases) == 4

    label = PackagingProcessEngine().process(_spec("label"))[0]
    assert label.blank_width == pytest.approx(label.width)
    assert label.blank_height == pytest.approx(label.height)
    assert label.creases == ()


def test_pipeline_passes_and_packages(tmp_path: Path, design: dict) -> None:
    result = _run(tmp_path, design)
    assert result.verdict == "PASS"
    assert result.packaged
    for name in ("cutlist.csv", "nesting.json", "nesting.svg", "quote.json", "quote.md", "product.docx", "report.html", "P1.dxf"):
        assert (tmp_path / "out" / name).is_file()


def test_crease_spacing_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["depth_mm"] = 10
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CREASE_SPACING_MIN" in _failed_ids(result)


def test_crease_width_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["crease_width_mm"] = 0.5 * design["materials"][0]["thickness"]
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "CREASE_WIDTH_MATCH" in _failed_ids(result)


def test_glue_tab_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["glue_tab_mm"] = 8
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "GLUE_TAB_WIDTH" in _failed_ids(result)


def test_bleed_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0].update({"print_colors": 2, "print_area_m2": 0.3, "bleed_mm": 0.5})
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PRINT_BLEED_MIN" in _failed_ids(result)


def test_print_area_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0].update({"print_colors": 1, "print_area_m2": 100})
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert {"INV_ITEMS", "PRINT_AREA_FITS"} & _failed_ids(result)


def test_print_area_evaluator_flags_oversize() -> None:
    from dataclasses import replace

    from core.evidence import FAIL
    from core.rules import Rule, RuleContext
    from verticals.packaging.rules import print_area

    item = PackagingProcessEngine().process(_spec("carton"))[0]
    oversized = replace(item, print_area_m2=item.blank_area_m2 * 2)
    outcome = print_area(
        Rule("PRINT_AREA_FITS", "印刷面积", "error", True, 0, "印刷面积不得超过展开面积"),
        RuleContext(design={}, data={"items": [oversized]}),
    )
    assert outcome.status == FAIL


def test_flute_load_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["load_kg"] = 300
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FLUTE_LOAD_CAPACITY" in _failed_ids(result)


def test_flute_category_rule(tmp_path: Path) -> None:
    design = _spec("card_box")
    material = _spec("carton")["materials"][0]
    design["materials"] = [material]
    design["items"][0]["material"] = material["id"]
    design["items"][0]["crease_width_mm"] = 6
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "FLUTE_CATEGORY" in _failed_ids(result)


def test_thickness_range_rule(tmp_path: Path, design: dict) -> None:
    design["materials"][0]["thickness"] = 9
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "PAPER_THICKNESS_RANGE" in _failed_ids(result)


def test_blank_size_rule(tmp_path: Path, design: dict) -> None:
    design["items"][0]["width_mm"] = 1000
    result = _run(tmp_path, design)
    assert result.verdict == "FAIL"
    assert "BLANK_SIZE_WITHIN_SHEET" in _failed_ids(result)


def test_quote_conservation_and_hours(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    quote = json.loads((tmp_path / "out" / "quote.json").read_text(encoding="utf-8"))
    assert quote["direct_cost"] == pytest.approx(sum(line["amount"] for line in quote["lines"]), abs=0.01)
    assert quote["total"] == pytest.approx(quote["direct_cost"] + quote["overhead"] + quote["margin"] + quote["tax"], abs=0.01)
    ids = {line["id"] for line in quote["lines"]}
    assert {"DIE", "CREASE", "GLUE", "SETUP"} <= ids
    assert quote["process_hours"]["die"] > 0
    assert quote["process_hours"]["total"] == pytest.approx(
        quote["process_hours"]["die"] + quote["process_hours"]["crease"] + quote["process_hours"]["print"] + quote["process_hours"]["glue"],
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


def test_dxf_layers_and_entities(tmp_path: Path, design: dict) -> None:
    _run(tmp_path, design)
    document = ezdxf.readfile(str(tmp_path / "out" / "P1.dxf"))
    assert not document.audit().errors
    layers = {layer.dxf.name for layer in document.layers}
    assert {"CUT", "CREASE", "PRINT", "LABEL"} <= layers
    types = {entity.dxftype() for entity in document.modelspace()}
    assert {"POLYLINE", "LINE", "TEXT"} <= types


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
        key = design["items"][0]["category"]
        counts[key] = counts.get(key, 0) + 1
    assert len(counts) == len(CATEGORIES)
    assert set(counts.values()) == {5}
