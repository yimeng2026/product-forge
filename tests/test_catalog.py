"""总目录与文档打包：行数、品类、缩略图，以及 zip 内的文件数。"""

from __future__ import annotations

import collections
import csv
import io
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from docx import Document as Word
from PIL import Image

from core.pipeline import InputError, build_catalog, pack_documents
from verticals.furniture.generator import CATEGORIES

from conftest import REPO_ROOT

SAMPLES_DIR = REPO_ROOT / "verticals" / "furniture" / "samples"
CSV_COLUMNS = ["序号", "规格", "品类", "产品", "尺寸_mm", "判定", "文件数", "报价", "币种", "目录", "Word"]


@pytest.fixture(scope="module")
def catalog(batch_100):
    return build_catalog(batch_100.out_dir)


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    return subprocess.run([sys.executable, "-m", "core.cli", *args], cwd=cwd, env=env, capture_output=True, text=True)


def test_catalog_has_one_row_per_product(batch_100, catalog):
    rows = catalog.rows
    assert len(rows) == 100
    assert [row.number for row in rows] == list(range(1, 101))
    assert [row.directory for row in rows] == [Path(item.out_dir).name for item in batch_100.items]
    assert collections.Counter(row.category for row in rows) == {label: 10 for _, label in CATEGORIES}
    assert all(row.verdict == "PASS" and row.document and row.thumbnail for row in rows)
    assert all(row.size.count("×") == 2 and row.quote_total > 0 and row.files > 0 for row in rows)


def test_catalog_csv_lists_every_product(catalog):
    with catalog.csv_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 100
    assert list(rows[0]) == CSV_COLUMNS
    assert [row["目录"] for row in rows] == [row.directory for row in catalog.rows]
    assert [row["品类"] for row in rows] == [row.category for row in catalog.rows]
    assert all(row["Word"] == "有" and row["判定"] == "PASS" for row in rows)


def test_catalog_html_embeds_a_thumbnail_for_every_product(catalog):
    html = catalog.html_path.read_text(encoding="utf-8")
    assert html.count('src="data:image/png;base64,') == 100
    assert "示意图，非渲染效果图" in html
    assert '<a href="wardrobe-001/product.docx">' in html
    assert not any(token in html for token in ("<script", "<link", "@import"))  # 自包含


def test_catalog_docx_opens_with_summary_and_product_tables(catalog):
    word = Word(catalog.docx_path)
    section = word.sections[0]
    assert abs(section.page_width.cm - 29.7) < 0.01 and abs(section.page_height.cm - 21.0) < 0.01
    assert len(word.tables) == 2
    assert len(word.tables[0].rows) == 1 + len(CATEGORIES)
    products = word.tables[1]
    assert len(products.rows) == 101
    assert [cell.text for cell in products.rows[0].cells] == ["序号", "缩略图", "品类", "产品", "尺寸 mm", "报价", "文件数", "判定", "目录"]
    assert len(word.inline_shapes) == 100
    for shape in word.inline_shapes:
        part = word.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed]
        assert Image.open(io.BytesIO(part.blob)).format == "PNG"
    cells = {cell.text for row in products.rows for cell in row.cells}
    assert {"衣柜", "PASS", "wardrobe-001"} <= cells


def test_pack_documents_zip_holds_every_word_and_the_catalog(batch_100, catalog):
    zip_path, count = pack_documents(batch_100.out_dir, batch_100.out_dir / "product-docs-100.zip")
    assert count == 102
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        assert archive.testzip() is None
        assert sorted(names) == sorted([f"{row.directory}/product.docx" for row in catalog.rows] + ["catalog.docx", "catalog.csv"])
        assert archive.read("wardrobe-001/product.docx") == (batch_100.out_dir / "wardrobe-001" / "product.docx").read_bytes()
        assert archive.read("catalog.docx") == catalog.docx_path.read_bytes()


def test_catalog_needs_a_batch_directory(tmp_path):
    with pytest.raises(InputError):
        build_catalog(tmp_path)
    with pytest.raises(InputError):
        pack_documents(tmp_path, tmp_path / "docs.zip")


def test_catalog_and_pack_docs_commands(tmp_path):
    out = tmp_path / "batch"
    assert run_cli("batch", str(SAMPLES_DIR), "--out", str(out), cwd=tmp_path).returncode == 0

    catalog = run_cli("catalog", str(out), cwd=tmp_path)
    assert catalog.returncode == 0, catalog.stderr
    assert "目录：共 3 个产品" in catalog.stdout
    assert all((out / name).is_file() for name in ("catalog.csv", "catalog.html", "catalog.docx"))

    packed = run_cli("pack-docs", str(out), "--out", str(out / "docs.zip"), cwd=tmp_path)
    assert packed.returncode == 0, packed.stderr
    assert "已打包 5 个文件" in packed.stdout
    with zipfile.ZipFile(out / "docs.zip") as archive:
        assert sorted(archive.namelist()) == [
            "bookcase/product.docx",
            "catalog.csv",
            "catalog.docx",
            "desk/product.docx",
            "wardrobe/product.docx",
        ]

    assert run_cli("catalog", str(tmp_path / "nowhere"), cwd=tmp_path).returncode == 4
