"""Word 交付文档 product.docx。

A4 版式，内容依次为：封面、产品概览、装配与板件示意图、板件清单、BOM 表、
每张大板的排版图、成本拆分、质量与证据摘要、DXF 文件清单。
图片由 Pillow 生成后按 16 cm 宽插入（200 DPI）。
"""

from __future__ import annotations

import io
from typing import Any, Callable, Mapping

from core.pipeline import Document, RunContext

from .artifacts import _CATEGORY_LABELS, _TOTAL_LABELS, _money, _num
from .dxf import LAYER_LABEL, LAYER_OUTLINE, LAYER_SHEET, hole_layer
from .images import DISCLAIMER, render_elevation, render_sheet
from .model import Panel, load_materials
from .nesting import nesting_to_dict

DOCUMENT_NAME = "product.docx"
DOCUMENT_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_BODY_FONT = ("Arial", "宋体")
_HEADING_FONT = ("Arial", "微软雅黑")
_INK = (17, 24, 39)
_GRAY = (107, 114, 128)
_BOM_CATEGORIES = ("material", "edge_band", "hardware")


class _Builder:
    """对 python-docx 的薄封装：页面、字体、标题、段落、表格、图片。"""

    def __init__(self) -> None:
        from docx import Document as Word
        from docx.oxml.ns import qn
        from docx.shared import Cm

        self._qn = qn
        self._word = Word()
        section = self._word.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        for name in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(section, name, Cm(2.5))
        self._font(self._word.styles["Normal"], _BODY_FONT, 10.5)
        self._font(self._word.styles["Heading 1"], _HEADING_FONT, 16, color=_INK, bold=True)
        self._font(self._word.styles["Heading 2"], _HEADING_FONT, 13, color=_INK, bold=True)

    def _font(self, target: Any, fonts: tuple[str, str], size: float, *, color: tuple[int, int, int] | None = None, bold: bool | None = None) -> None:
        from docx.shared import Pt, RGBColor

        target.font.name = fonts[0]
        target.font.size = Pt(size)
        if bold is not None:
            target.font.bold = bold
        if color is not None:
            target.font.color.rgb = RGBColor(*color)
        target._element.get_or_add_rPr().get_or_add_rFonts().set(self._qn("w:eastAsia"), fonts[1])

    def heading(self, text: str, level: int = 1) -> None:
        self._word.add_heading(text, level=level)

    def para(self, text: str, *, size: float = 10.5, bold: bool = False, center: bool = False, color: tuple[int, int, int] | None = None) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        paragraph = self._word.add_paragraph()
        if center:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._font(paragraph.add_run(text), _BODY_FONT, size, color=color, bold=bold)

    def table(self, headers: list[str], rows: list[list[Any]]) -> None:
        table = self._word.add_table(rows=1, cols=len(headers), style="Table Grid")
        for cell, header in zip(table.rows[0].cells, headers):
            cell.text = header
            for run in cell.paragraphs[0].runs:
                self._font(run, _BODY_FONT, 9, bold=True)
        for row in rows:
            cells = table.add_row().cells
            for cell, value in zip(cells, row):
                cell.text = "" if value is None else str(value)
                for run in cell.paragraphs[0].runs:
                    self._font(run, _BODY_FONT, 9)

    def picture(self, png: bytes, caption: str) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm

        paragraph = self._word.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.add_run().add_picture(io.BytesIO(png), width=Cm(16))
        self.para(caption, size=9, center=True, color=_GRAY)

    def section(self, title: str, body: Callable[[], None]) -> None:
        self._word.add_page_break()
        self.heading(title)
        try:
            body()
        except (KeyError, TypeError, ValueError) as exc:
            self.para(f"无法生成：{exc}", color=_GRAY)

    def save(self) -> bytes:
        buffer = io.BytesIO()
        self._word.save(buffer)
        return buffer.getvalue()


def _bands_text(panel: Panel) -> str:
    if not panel.bands:
        return "—"
    if len(panel.bands) == 4 and len(set(panel.bands.values())) == 1:
        return f"四边:{next(iter(panel.bands.values()))}"
    return " ".join(f"{edge}:{band}" for edge, band in sorted(panel.bands.items()))


def _cover(doc: _Builder, project: str, evidence: Mapping[str, Any]) -> None:
    for _ in range(4):
        doc.para("")
    doc.para(project, size=28, bold=True, center=True)
    doc.para("产品交付文档", size=16, center=True, color=_GRAY)
    doc.para("")
    code = evidence["code"]
    doc.table(
        ["项目", "内容"],
        [
            ["生成时间", evidence["created_at"]],
            ["运行编号", evidence["run_id"]],
            ["判定", evidence["verdict"]],
            ["规则包", f"{evidence['rule_pack']['id']}@{evidence['rule_pack']['version']}"],
            ["代码", (code["commit"] or "不在 git 仓库中")[:12]],
            ["输入", evidence["input"]["path"]],
        ],
    )
    doc.para("")
    doc.para(f"本文件由 product-forge 自动生成。标注“{DISCLAIMER}”的图只表示结构与位置。", size=9, center=True, color=_GRAY)


def _overview(doc: _Builder, ctx: RunContext) -> None:
    def body() -> None:
        design = ctx.design
        room, process = design["room"], design["process"]
        doc.para(
            f"房间 {_num(room['width'])}×{_num(room['depth'])}×{_num(room['height'])} mm；"
            f"锯缝 {_num(process['kerf'])} mm，修边余量 {_num(process['trim'])} mm。"
        )
        doc.table(
            ["柜体", "名称", "宽×深×高 mm", "门", "抽屉", "层板"],
            [
                [c["id"], c["name"], f"{_num(c['width'])}×{_num(c['depth'])}×{_num(c['height'])}",
                 len(c.get("doors", [])), len(c.get("drawers", [])), c.get("carcass", {}).get("shelf_count", 0)]
                for c in design["cabinets"]
            ],
        )
        doc.table(
            ["板材", "名称", "厚 mm", "大板 mm", "纹理", "单价"],
            [
                [m["id"], m["name"], _num(m["thickness"]), f"{_num(m['sheet']['length'])}×{_num(m['sheet']['width'])}",
                 "有" if m["grain"] else "无", _money(m["price_per_sheet"])]
                for m in design["materials"]
            ],
        )
        panels: list[Panel] = ctx.data.get("panels", [])
        if panels:
            holes = sum(len(panel.holes) * panel.qty for panel in panels)
            doc.para(f"共 {len(panels)} 种板件、{sum(panel.qty for panel in panels)} 件、{holes} 个孔。")
        quote = ctx.data.get("quote")
        if quote is not None:
            doc.para(f"报价总额 {_money(quote.to_dict()['totals']['total'])} {quote.currency}。")

    doc.section("产品概览", body)


def _schematic(doc: _Builder, ctx: RunContext) -> None:
    doc.section("装配与板件示意图", lambda: doc.picture(render_elevation(ctx.design), f"图 1 柜体正视图（{DISCLAIMER}）"))


def _cutlist(doc: _Builder, ctx: RunContext) -> None:
    def body() -> None:
        if "panels" not in ctx.data:
            doc.para("未生成：前置阶段未通过。", color=_GRAY)
            return
        materials = load_materials(ctx.design)
        doc.table(
            ["板件", "名称", "板材", "厚 mm", "长×宽 mm", "数量", "封边", "孔"],
            [
                [p.id, p.name, materials[p.material_id].name, _num(p.thickness), f"{_num(p.length)}×{_num(p.width)}",
                 p.qty, _bands_text(p), len(p.holes)]
                for p in ctx.data["panels"]
            ],
        )

    doc.section("板件清单", body)


def _bom(doc: _Builder, ctx: RunContext) -> None:
    def body() -> None:
        if "quote" not in ctx.data:
            doc.para("未生成：前置阶段未通过。", color=_GRAY)
            return
        lines = [line for line in ctx.data["quote"].to_dict()["lines"] if line["category"] in _BOM_CATEGORIES]
        doc.table(
            ["类别", "项目", "数量", "单位"],
            [[_CATEGORY_LABELS[line["category"]], line["description"], _num(line["quantity"]), line["unit"]] for line in lines],
        )

    doc.section("BOM 表", body)


def _nesting(doc: _Builder, ctx: RunContext) -> None:
    def body() -> None:
        if "nesting" not in ctx.data:
            doc.para("未生成：前置阶段未通过。", color=_GRAY)
            return
        panels: list[Panel] = ctx.data["panels"]
        nesting = ctx.data["nesting"]
        data = nesting_to_dict(nesting, load_materials(ctx.design), panels)
        by_id = {panel.id: panel for panel in panels}
        for index, sheet in enumerate(data["sheets"], start=2):
            doc.heading(f"{sheet['sheet_id']} · {sheet['material_name']}", level=2)
            doc.picture(
                render_sheet(sheet, by_id, kerf=nesting.kerf, trim=nesting.trim),
                f"图 {index} {sheet['sheet_id']} 排版图（与 {sheet['sheet_id']}.dxf 对应）",
            )

    doc.section("排版图", body)


def _cost(doc: _Builder, ctx: RunContext) -> None:
    def body() -> None:
        if "quote" not in ctx.data:
            doc.para("未生成：前置阶段未通过。", color=_GRAY)
            return
        data = ctx.data["quote"].to_dict()
        doc.table(
            ["类别", "项目", "数量", "单位", "单价", "金额"],
            [
                [_CATEGORY_LABELS[line["category"]], line["description"], _num(line["quantity"]), line["unit"],
                 _money(line["unit_price"]), _money(line["amount"])]
                for line in data["lines"]
            ],
        )
        doc.para("")
        doc.table(["项目", f"金额（{data['currency']}）"], [[label, _money(data["totals"][key])] for key, label in _TOTAL_LABELS])

    doc.section("成本拆分", body)


def _evidence(doc: _Builder, evidence: Mapping[str, Any]) -> None:
    def body() -> None:
        summary = evidence["summary"]
        doc.para(
            f"判定 {evidence['verdict']}：PASS {summary['PASS']}，FAIL {summary['FAIL']}，"
            f"NOT_VERIFIED {summary['NOT_VERIFIED']}，SKIPPED {summary['SKIPPED']}。"
        )
        doc.table(
            ["项目", "内容"],
            [
                ["输入", f"{evidence['input']['path']}（sha256 {evidence['input']['sha256']}）"],
                ["规则包", f"{evidence['rule_pack']['id']}@{evidence['rule_pack']['version']}（sha256 {evidence['rule_pack']['sha256']}）"],
                ["代码", f"commit {evidence['code']['commit'] or '无'}，源码指纹 {evidence['code']['source_sha256']}"],
            ],
        )
        doc.table(
            ["检查项", "类型", "状态", "严重度", "结论"],
            [[check["id"], check["kind"], check["status"], check["severity"], check["message"]] for check in evidence["checks"]],
        )

    doc.section("质量与证据摘要", body)


def _dxf_files(doc: _Builder, ctx: RunContext, evidence: Mapping[str, Any]) -> None:
    def body() -> None:
        if "nesting" not in ctx.data:
            doc.para("未生成：前置阶段未通过。", color=_GRAY)
            return
        panels: list[Panel] = ctx.data["panels"]
        nesting = ctx.data["nesting"]
        data = nesting_to_dict(nesting, load_materials(ctx.design), panels)
        by_id = {panel.id: panel for panel in panels}
        digests = {item["name"]: item["sha256"] for item in evidence["artifacts"]}
        rows = []
        for sheet in data["sheets"]:
            layers = {LAYER_SHEET, LAYER_OUTLINE, LAYER_LABEL}
            for placement in sheet["placements"]:
                layers |= {hole_layer(hole) for hole in by_id[placement["part_id"]].holes}
            name = f"{sheet['sheet_id']}.dxf"
            rows.append(
                [name, sheet["sheet_id"], sheet["material_name"], f"{_num(sheet['length_mm'])}×{_num(sheet['width_mm'])}",
                 len(sheet["placements"]), "、".join(sorted(layers)), digests.get(name, "—")]
            )
        doc.table(["文件", "大板", "板材", "尺寸 mm", "板件", "图层", "sha256"], rows)

    doc.section("DXF 文件清单", body)


def build_product_document(ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
    """生成 Word 交付文档。"""
    doc = _Builder()
    design = ctx.design
    project = design.get("project", {}).get("name", "未命名项目") if isinstance(design, dict) else "未命名项目"
    _cover(doc, project, evidence)
    _overview(doc, ctx)
    _schematic(doc, ctx)
    _cutlist(doc, ctx)
    _bom(doc, ctx)
    _nesting(doc, ctx)
    _cost(doc, ctx)
    _evidence(doc, evidence)
    _dxf_files(doc, ctx, evidence)
    return Document(name=DOCUMENT_NAME, role="document", media_type=DOCUMENT_MEDIA_TYPE, content=doc.save())
