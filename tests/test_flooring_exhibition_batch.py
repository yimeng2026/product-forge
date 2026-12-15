"""跨行业批量：地板/木饰面 50 + 展陈/展台 50，固定种子一次 batch 全部 PASS，产物齐全。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.pipeline import run_batch
from core.pipeline.catalog import build_catalog
from verticals.exhibition.generator import generate_specs as generate_exhibition
from verticals.flooring.generator import generate_specs as generate_flooring

SEED = 20261221
COUNT = 50


@pytest.fixture(scope="session")
def flooring_exhibition_batch(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("flooring-exhibition")
    specs_dir = root / "specs"
    specs_dir.mkdir()
    for generator in (generate_flooring, generate_exhibition):
        for name, design in generator(COUNT, SEED):
            (specs_dir / name).write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_batch(specs_dir, root / "out", jobs=4)


def test_batch_has_hundred_products_and_all_pass(flooring_exhibition_batch) -> None:
    assert len(flooring_exhibition_batch.items) == 2 * COUNT
    assert flooring_exhibition_batch.failures == []
    assert all(item.verdict == "PASS" and item.packaged for item in flooring_exhibition_batch.items)
    assert flooring_exhibition_batch.exit_code == 0


def test_every_package_contains_full_deliverables(flooring_exhibition_batch) -> None:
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
    for item in flooring_exhibition_batch.items:
        product_dir = Path(flooring_exhibition_batch.out_dir) / Path(item.out_dir).name
        names = {path.name for path in product_dir.iterdir()}
        assert set(required) <= names, (item.spec, sorted(set(required) - names))
        assert any(name.endswith(".dxf") for name in names), item.spec
        evidence = json.loads((product_dir / "evidence.json").read_text(encoding="utf-8"))
        assert evidence["verdict"] == "PASS"
        assert any(artifact["name"] == "product.docx" for artifact in evidence["artifacts"])


def test_categories_are_distinct(flooring_exhibition_batch) -> None:
    categories = {item.category for item in flooring_exhibition_batch.items}
    assert len(categories) == 20


def test_catalog_lists_hundred_rows(flooring_exhibition_batch) -> None:
    result = build_catalog(Path(flooring_exhibition_batch.out_dir))
    assert len(result.rows) == 2 * COUNT
    assert result.csv_path.is_file()
    rows = result.csv_path.read_text(encoding="utf-8-sig").strip().splitlines()
    assert len(rows) == 2 * COUNT + 1
    assert result.rows[0].thumbnail is not None
