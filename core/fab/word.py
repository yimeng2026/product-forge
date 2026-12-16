"""Word 交付文档的通用构件：页面、字体、标题、段落、表格、图片。

A4 纵向或横向；正文与标题都用中文字体，找不到字体时 python-docx 会退回默认字体，
图片里的中文由 core.fab.images 保证不会出现方框。
"""

from __future__ import annotations

import io
from typing import Any, Callable, Mapping, Sequence

from docx import Document as _Word
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from core.fab.images import render_sheet_png

BODY_FONT = ("Arial", "宋体")
HEADING_FONT = ("Arial", "微软雅黑")
INK = (17, 24, 39)
GRAY = (107, 114, 128)
MUTED = (71, 85, 105)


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


def add_quality_section(
    document: WordDocument,
    evidence: Mapping[str, Any],
    title: str = "质量与证据摘要",
    *,
    color: tuple[int, int, int] = MUTED,
) -> None:
    def body() -> None:
        checks = evidence.get("checks", [])
        failed_checks = [check for check in checks if check["status"] == "FAIL"]
        document.para(f"判定：{evidence.get('verdict', '')}（共 {len(checks)} 项检查，未通过 {len(failed_checks)} 项）", size=10)
        rows = [
            [check["id"], check["kind"], check["severity"], check["status"], check["message"][:60]]
            for check in checks[:60]
            if check["status"] != "PASS" or check["kind"] in ("rule", "gate")
        ]
        if rows:
            document.table(["检查项", "类型", "严重度", "状态", "说明"], rows, widths_cm=[4.4, 2.2, 1.8, 2.2, 6.4], size=8)
        else:
            document.para("全部检查通过。")
        input_info = evidence.get("input", {})
        rule_pack = evidence.get("rule_pack", {})
        document.para(
            f"输入摘要 {str(input_info.get('sha256', ''))[:16]}…，规则包 {rule_pack.get('id', '')} {rule_pack.get('version', '')}"
            f"（内容摘要 {str(rule_pack.get('sha256', ''))[:16]}…）",
            size=8.5,
            color=color,
        )

    document.section(title, body)


def add_dxf_list_section(document: WordDocument, evidence: Mapping[str, Any], title: str = "DXF 文件清单") -> None:
    def body() -> None:
        rows = [
            [artifact["name"], artifact["role"], f"{artifact['bytes']:,}", artifact["sha256"][:16] + "…"]
            for artifact in evidence.get("artifacts", [])
            if artifact["name"].endswith(".dxf")
        ]
        if rows:
            document.table(["文件", "用途", "字节", "摘要"], rows, widths_cm=[4.0, 3.0, 3.0, 7.0], size=8)
        else:
            document.para("本次没有生成 DXF。")

    document.section(title, body)


def add_nesting_section(
    document: WordDocument,
    nesting: Mapping[str, Any],
    title: str = "排版图",
    width_cm: float = 16.0,
) -> None:
    def body() -> None:
        for sheet in nesting["sheets"]:
            png = render_sheet_png(sheet, trim_mm=float(nesting["trim_mm"]), title=f"{sheet['sheet_id']}　{sheet['material_name']}")
            document.picture(png, f"{sheet['sheet_id']}：{sheet['material_name']}，{len(sheet['placements'])} 件", width_cm=width_cm)
        if not nesting["sheets"]:
            document.para("本次没有排版结果。")

    document.section(title, body)


def add_cost_section(
    document: WordDocument,
    quote: Mapping[str, Any],
    title: str = "成本拆分",
    hours_note: str | None = None,
) -> None:
    def body() -> None:
        document.table(
            ["项目", "说明", "数量", "单位", "单价", "金额"],
            [
                [line["label"], line["detail"], f"{line['quantity']:,.2f}", line["unit"], f"{line['unit_price']:,.2f}", f"{line['amount']:,.2f}"]
                for line in quote["lines"]
            ]
            + [
                ["", "", "", "", "直接成本", f"{quote['direct_cost']:,.2f}"],
                ["", "", "", "", "管理费", f"{quote['overhead']:,.2f}"],
                ["", "", "", "", "毛利", f"{quote['margin']:,.2f}"],
                ["", "", "", "", "税", f"{quote['tax']:,.2f}"],
                ["", "", "", "", "合计", f"{quote['total']:,.2f}"],
            ],
            widths_cm=[3.2, 5.6, 2.0, 1.2, 2.4, 2.6],
            size=8.5,
        )
        if hours_note:
            document.para(hours_note, size=9, color=MUTED)

    document.section(title, body)
