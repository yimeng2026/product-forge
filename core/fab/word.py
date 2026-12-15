"""Word 交付文档的通用构件：页面、字体、标题、段落、表格、图片。

A4 纵向或横向；正文与标题都用中文字体，找不到字体时 python-docx 会退回默认字体，
图片里的中文由 core.fab.images 保证不会出现方框。
"""

from __future__ import annotations

import io
from typing import Any, Callable, Sequence

from docx import Document as _Word
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BODY_FONT = ("Arial", "宋体")
HEADING_FONT = ("Arial", "微软雅黑")
INK = (17, 24, 39)
GRAY = (107, 114, 128)


class WordDocument:
    def __init__(self, *, landscape: bool = False, margins_cm: float = 2.0) -> None:
        self._doc = _Word()
        section = self._doc.sections[0]
        section.page_width, section.page_height = (Cm(29.7), Cm(21.0)) if landscape else (Cm(21.0), Cm(29.7))
        for name in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(section, name, Cm(margins_cm))
        self._font(self._doc.styles["Normal"], BODY_FONT, 10.5)
        self._font(self._doc.styles["Heading 1"], HEADING_FONT, 16, bold=True, color=INK)
        self._font(self._doc.styles["Heading 2"], HEADING_FONT, 12.5, bold=True, color=INK)

    def _font(
        self,
        target: Any,
        fonts: tuple[str, str],
        size: float,
        *,
        bold: bool | None = None,
        color: tuple[int, int, int] | None = None,
    ) -> None:
        target.font.name = fonts[0]
        target.font.size = Pt(size)
        if bold is not None:
            target.font.bold = bold
        if color is not None:
            target.font.color.rgb = RGBColor(*color)
        target._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), fonts[1])

    def heading(self, text: str, level: int = 1) -> None:
        self._doc.add_heading(text, level=level)

    def para(self, content: str = "", *, size: float = 10.5, bold: bool = False, center: bool = False, color: tuple[int, int, int] | None = None) -> None:
        paragraph = self._doc.add_paragraph()
        if center:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._font(paragraph.add_run(content), BODY_FONT, size, bold=bold, color=color)

    def table(self, headers: Sequence[str], rows: Sequence[Sequence[Any]], *, widths_cm: Sequence[float] | None = None, size: float = 9.0) -> None:
        table = self._doc.add_table(rows=1, cols=len(headers), style="Table Grid")
        table.autofit = widths_cm is None
        if widths_cm:
            for column, width in zip(table.columns, widths_cm):
                column.width = Cm(width)
        for cell, header in zip(table.rows[0].cells, headers):
            cell.text = str(header)
            for run in cell.paragraphs[0].runs:
                self._font(run, BODY_FONT, size, bold=True)
        for row in rows:
            cells = table.add_row().cells
            for cell, value in zip(cells, row):
                cell.text = "" if value is None else str(value)
                for run in cell.paragraphs[0].runs:
                    self._font(run, BODY_FONT, size)

    def picture(self, png: bytes, caption: str, *, width_cm: float = 16.0) -> None:
        paragraph = self._doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.add_run().add_picture(io.BytesIO(png), width=Cm(width_cm))
        self.para(caption, size=9, center=True, color=GRAY)

    def section(self, title: str, body: Callable[[], None], *, page_break: bool = True) -> None:
        if page_break:
            self._doc.add_page_break()
        self.heading(title)
        try:
            body()
        except (KeyError, TypeError, ValueError) as exc:
            self.para(f"无法生成：{exc}", color=GRAY)

    def save(self) -> bytes:
        buffer = io.BytesIO()
        self._doc.save(buffer)
        return buffer.getvalue()
