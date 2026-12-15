"""跨行业批量：标识 50 + 包装 50，固定种子一次 batch 全部 PASS，产物齐全。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.pipeline import run_batch
from core.pipeline.catalog import build_catalog
from verticals.packaging.generator import generate_specs as generate_packaging
from verticals.signage.generator import generate_specs as generate_signage

SEED = 20261218
COUNT = 50


@pytest.fixture(scope="session")
def sigpack_batch(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("sigpack")
    specs_dir = root / "specs"
    specs_dir.mkdir()
    for generator in (generate_signage, generate_packaging):
        for name, design in generator(COUNT, SEED):
            (specs_dir / name).write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_batch(specs_dir, root / "out", jobs=4)


def test_batch_has_hundred_products_and_all_pass(sigpack_batch) -> None:
    assert len(sigpack_batch.items) == 2 * COUNT
    assert sigpack_batch.failures == []
    assert all(item.verdict == "PASS" and item.packaged for item in sigpack_batch.items)
    assert sigpack_batch.exit_code == 0


def test_every_package_contains_full_deliverables(sigpack_batch) -> None:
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
    for item in sigpack_batch.items:
        product_dir = Path(sigpack_batch.out_dir) / Path(item.out_dir).name
        names = {path.name for path in product_dir.iterdir()}
        assert set(required) <= names, (item.spec, sorted(set(required) - names))
        assert any(name.endswith(".dxf") for name in names), item.spec
        evidence = json.loads((product_dir / "evidence.json").read_text(encoding="utf-8"))
        assert evidence["verdict"] == "PASS"
        assert any(artifact["name"] == "product.docx" for artifact in evidence["artifacts"])


def test_sigpack_categories_are_distinct(sigpack_batch) -> None:
    categories = {item.category for item in sigpack_batch.items}
    assert len(categories) == 20


def test_catalog_lists_hundred_rows(sigpack_batch) -> None:
    result = build_catalog(Path(sigpack_batch.out_dir))
    assert len(result.rows) == 2 * COUNT
    assert result.csv_path.is_file()
    rows = result.csv_path.read_text(encoding="utf-8-sig").strip().splitlines()
    assert len(rows) == 2 * COUNT + 1
    assert result.rows[0].thumbnail is not None
