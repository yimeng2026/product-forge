"""跨行业批量：办公家具 50 + 酒店家具 50，固定种子一次 batch 全部 PASS，产物齐全。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.pipeline import run_batch
from core.pipeline.catalog import build_catalog
from verticals.hospitalityfurniture.generator import generate_specs as generate_hospitality
from verticals.officefurniture.generator import generate_specs as generate_office

SEED = 20261222
COUNT = 50


@pytest.fixture(scope="session")
def office_hospitality_batch(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("office-hospitality")
    specs_dir = root / "specs"
    specs_dir.mkdir()
    for generator in (generate_office, generate_hospitality):
        for name, design in generator(COUNT, SEED):
            (specs_dir / name).write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_batch(specs_dir, root / "out", jobs=4)


def test_batch_has_hundred_products_and_all_pass(office_hospitality_batch) -> None:
    assert len(office_hospitality_batch.items) == 2 * COUNT
    assert office_hospitality_batch.failures == []
    assert all(item.verdict == "PASS" and item.packaged for item in office_hospitality_batch.items)
    assert office_hospitality_batch.exit_code == 0


def test_every_package_contains_full_deliverables(office_hospitality_batch) -> None:
    required = (
        "product.docx",
        "cutlist.csv",
        "nesting.json",
        "nesting.svg",
        "quote.json",
        "quote.md",
        "report.html",
        "evidence.json",
        "manifest.json",
        "delivery.zip",
    )
    for item in office_hospitality_batch.items:
        product_dir = Path(office_hospitality_batch.out_dir) / Path(item.out_dir).name
        names = {path.name for path in product_dir.iterdir()}
        assert set(required) <= names, (item.spec, sorted(set(required) - names))
        assert any(name.endswith(".dxf") for name in names), item.spec
        evidence = json.loads((product_dir / "evidence.json").read_text(encoding="utf-8"))
        assert evidence["verdict"] == "PASS"
        assert any(artifact["name"] == "product.docx" for artifact in evidence["artifacts"])


def test_categories_are_distinct(office_hospitality_batch) -> None:
    categories = {item.category for item in office_hospitality_batch.items}
    assert len(categories) == 20


def test_catalog_lists_hundred_rows(office_hospitality_batch) -> None:
    result = build_catalog(Path(office_hospitality_batch.out_dir))
    assert len(result.rows) == 2 * COUNT
    assert result.csv_path.is_file()
    rows = result.csv_path.read_text(encoding="utf-8-sig").strip().splitlines()
    assert len(rows) == 2 * COUNT + 1
    assert result.rows[0].thumbnail is not None
