"""Word 交付文档：能打开，含标题、表格、图片；证据记录其摘要；缺字体时不得冒充通过。"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from docx import Document as Word
from PIL import Image

from core.evidence import FAIL, PASS, sha256_file, verify_output
from core.pipeline import run_vertical
from verticals.furniture import images
from verticals.furniture.document import DOCUMENT_MEDIA_TYPE, DOCUMENT_NAME
from verticals.furniture.images import FontNotFound, find_cjk_font
from verticals.furniture.vertical import FurnitureVertical

from conftest import SAMPLE_PATH, checks_by_id

HEADINGS = ["产品概览", "装配与板件示意图", "板件清单", "BOM 表", "排版图", "成本拆分", "质量与证据摘要", "DXF 文件清单"]
PICTURE_WIDTH_EMU = 16 * 360000


@pytest.fixture(scope="module")
def word(sample_run) -> Word:
    return Word(sample_run.out_dir / DOCUMENT_NAME)


def test_document_opens_with_cover_and_section_headings(word):
    text = "\n".join(paragraph.text for paragraph in word.paragraphs)
    assert "产品交付文档" in text
    assert [paragraph.text for paragraph in word.paragraphs if paragraph.style.name == "Heading 1"] == HEADINGS
    assert any("示意图，非渲染效果图" in paragraph.text for paragraph in word.paragraphs)


def test_document_is_a4_with_tables_carrying_product_data(word):
    section = word.sections[0]
    assert abs(section.page_width.cm - 21) < 0.01 and abs(section.page_height.cm - 29.7) < 0.01
    assert len(word.tables) >= 9
    cells = {cell.text for table in word.tables for row in table.rows for cell in row.cells}
    for expected in ("C1.side.left", "左侧板", "M18_OAK", "阻尼铰链", "报价总额", "ROOM_FIT", "S1.dxf", "PASS"):
        assert expected in cells


def test_document_images_are_png_at_150_to_200_dpi(word, sample_run):
    sheets = json.loads((sample_run.out_dir / "nesting.json").read_text(encoding="utf-8"))["sheets"]
    shapes = list(word.inline_shapes)
    assert len(shapes) == 1 + len(sheets)  # 一张正视图 + 每张大板一张排版图
    for shape in shapes:
        assert shape.width == PICTURE_WIDTH_EMU
        part = word.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed]
        image = Image.open(io.BytesIO(part.blob))
        assert image.format == "PNG"
        dpi = image.width / (shape.width / 914400)
        assert 150 <= dpi <= 200


def test_evidence_records_document_and_package_contains_it(sample_run, registry):
    recorded = {item["name"]: item for item in sample_run.evidence["artifacts"]}
    item = recorded[DOCUMENT_NAME]
    assert (item["role"], item["media_type"]) == ("document", DOCUMENT_MEDIA_TYPE)
    assert item["sha256"] == sha256_file(sample_run.out_dir / DOCUMENT_NAME)
    with zipfile.ZipFile(sample_run.out_dir / "delivery.zip") as archive:
        assert DOCUMENT_NAME in archive.namelist()
    assert verify_output(sample_run.out_dir, registry).status == PASS


def test_cjk_font_renders_chinese_instead_of_tofu():
    path, index = find_cjk_font()
    assert Path(path).is_file()
    font = images._font(32)
    rendered = bytes(font.getmask("板"))
    assert rendered and rendered != bytes(font.getmask("\U0001f600"))  # 与缺字框不同，说明确实有这个字形


def test_missing_font_is_an_error_not_a_box(monkeypatch):
    monkeypatch.setattr(images, "_CANDIDATES", ())
    monkeypatch.setattr(images.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("no fc-match")))
    find_cjk_font.cache_clear()
    try:
        with pytest.raises(FontNotFound, match="中文字体"):
            find_cjk_font()
    finally:
        find_cjk_font.cache_clear()


def test_document_failure_fails_the_gate(tmp_path):
    class BrokenDocument(FurnitureVertical):
        def document(self, ctx, evidence):
            raise RuntimeError("模拟字体缺失")

    result = run_vertical(BrokenDocument(), SAMPLE_PATH, tmp_path / "out")
    assert checks_by_id(result.evidence)["gate:document"]["status"] == FAIL
    assert result.verdict == FAIL
    assert not result.packaged
    assert not (result.out_dir / DOCUMENT_NAME).exists()
