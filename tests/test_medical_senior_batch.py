"""跨行业批量：医疗家具 50 + 养老家具 50，固定种子一次 batch 全部 PASS，产物齐全。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.pipeline import run_batch
from core.pipeline.catalog import build_catalog
from verticals.medicalfurniture.generator import generate_specs as generate_medical
from verticals.seniorfurniture.generator import generate_specs as generate_senior

SEED = 20261224
COUNT = 50


@pytest.fixture(scope="session")
def medical_senior_batch(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("medical-senior")
    specs_dir = root / "specs"
    specs_dir.mkdir()
    for generator in (generate_medical, generate_senior):
        for name, design in generator(COUNT, SEED):
            (specs_dir / name).write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return run_batch(specs_dir, root / "out", jobs=4)


def test_batch_has_hundred_products_and_all_pass(medical_senior_batch) -> None:
    assert len(medical_senior_batch.items) == 2 * COUNT
    assert medical_senior_batch.failures == []
    assert all(item.verdict == "PASS" and item.packaged for item in medical_senior_batch.items)
    assert medical_senior_batch.exit_code == 0


def test_every_package_contains_full_deliverables(medical_senior_batch) -> None:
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
    for item in medical_senior_batch.items:
        product_dir = Path(medical_senior_batch.out_dir) / Path(item.out_dir).name
        names = {path.name for path in product_dir.iterdir()}
        assert set(required) <= names, (item.spec, sorted(set(required) - names))
        assert any(name.endswith(".dxf") for name in names), item.spec
        evidence = json.loads((product_dir / "evidence.json").read_text(encoding="utf-8"))
        assert evidence["verdict"] == "PASS"
        assert any(artifact["name"] == "product.docx" for artifact in evidence["artifacts"])


def test_categories_are_distinct(medical_senior_batch) -> None:
    by_vertical: dict[str, set[str]] = {}
    for item in medical_senior_batch.items:
        name = Path(item.spec).name
        vertical = "medicalfurniture" if name.startswith("medicalfurniture") else "seniorfurniture"
        by_vertical.setdefault(vertical, set()).add(item.category)
    # 两个垂直各有 10 个品类；两个垂直都叫「床头柜」，所以全局去重后是 19 个品类名。
    assert {key: len(value) for key, value in by_vertical.items()} == {
        "medicalfurniture": 10,
        "seniorfurniture": 10,
    }
    assert len({item.category for item in medical_senior_batch.items}) == 19


def test_catalog_lists_hundred_rows(medical_senior_batch) -> None:
    result = build_catalog(Path(medical_senior_batch.out_dir))
    assert len(result.rows) == 2 * COUNT
    assert result.csv_path.is_file()
    rows = result.csv_path.read_text(encoding="utf-8-sig").strip().splitlines()
    assert len(rows) == 2 * COUNT + 1
    assert result.rows[0].thumbnail is not None
