"""家具垂直的报告章节。"""

from __future__ import annotations

from typing import Callable

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .artifacts import _CATEGORY_LABELS, _TOTAL_LABELS, _num, render_nesting_svg
from .costing import Quote
from .model import Panel, load_materials
from .nesting import nesting_to_dict


def _section(section_id: str, title: str, build: Callable[[], str]) -> ReportSection:
    try:
        html = build()
    except (KeyError, TypeError, ValueError) as exc:
        html = f'<p class="note">无法生成：{escape(exc)}</p>'
    return ReportSection(id=section_id, title=title, html=html)


def _not_generated(section_id: str, title: str) -> ReportSection:
    return ReportSection(id=section_id, title=title, html='<p class="note">未生成：前置阶段未通过。</p>')


def _overview(ctx: RunContext) -> str:
    design = ctx.design
    room = design["room"]
    process = design["process"]
    rows = []
    for cabinet in design["cabinets"]:
        rows.append(
            [
                cabinet["id"],
                cabinet["name"],
                f"{_num(cabinet['width'])}×{_num(cabinet['depth'])}×{_num(cabinet['height'])}",
                f"x={_num(cabinet['x'])}，z={_num(cabinet['z'])}",
                len(cabinet.get("doors", [])),
                len(cabinet.get("drawers", [])),
                cabinet.get("carcass", {}).get("shelf_count", 0),
            ]
        )
    intro = (
        f"<p>项目：{escape(design['project']['name'])} · 房间 {_num(room['width'])}×{_num(room['depth'])}×{_num(room['height'])} mm · "
        f"锯缝 {_num(process['kerf'])} mm · 修边余量 {_num(process['trim'])} mm</p>"
    )
    return intro + table(["柜体", "名称", "宽×深×高 mm", "位置 mm", "门", "抽屉", "层板"], rows)


def _cutlist(ctx: RunContext) -> str:
    panels: list[Panel] = ctx.data["panels"]
    materials = load_materials(ctx.design)
    rows = []
    for panel in panels:
        bands = "—"
        if panel.bands:
            if len(set(panel.bands.values())) == 1 and len(panel.bands) == 4:
                bands = f"四边:{next(iter(panel.bands.values()))}"
            else:
                bands = " ".join(f"{edge}:{band}" for edge, band in sorted(panel.bands.items()))
        rows.append(
            [
                panel.id,
                panel.name,
                materials[panel.material_id].name,
                _num(panel.thickness),
                f"{_num(panel.length)}×{_num(panel.width)}",
                panel.qty,
                "顺纹" if panel.grain_aligned else "—",
                bands,
                len(panel.holes),
            ]
        )
    return table(["板件", "名称", "板材", "厚 mm", "长×宽 mm", "数量", "纹理", "封边", "孔"], rows)


def _nesting(ctx: RunContext) -> str:
    panels: list[Panel] = ctx.data["panels"]
    nesting = ctx.data["nesting"]
    data = nesting_to_dict(nesting, load_materials(ctx.design), panels)
    note = (
        f'<p class="note">共 {data["totals"]["sheets"]} 张大板、{data["totals"]["placements"]} 件；'
        f"锯缝 {_num(data['kerf_mm'])} mm，修边余量 {_num(data['trim_mm'])} mm；虚线为可用区，箭头为纹理方向。</p>"
    )
    return note + render_nesting_svg(data)


def _quote(ctx: RunContext) -> str:
    quote: Quote = ctx.data["quote"]
    data = quote.to_dict()
    usage_rows = [
        [
            item["material_name"],
            _num(item["thickness_mm"]),
            item["sheets"],
            f"{item['sheet_area_m2']:.3f}",
            f"{item['parts_area_m2']:.3f}",
            f"{item['kerf_area_m2']:.3f}",
            f"{item['offcut_area_m2']:.3f}",
            f"{item['utilization']:.1%}",
        ]
        for item in data["usage"]
    ]
    line_rows = [
        [
            _CATEGORY_LABELS[line["category"]],
            line["description"],
            _num(line["quantity"]),
            line["unit"],
            f"{line['unit_price']:,.2f}",
            f"{line['amount']:,.2f}",
        ]
        for line in data["lines"]
    ]
    total_rows = [[label, f"{data['totals'][key]:,.2f}"] for key, label in _TOTAL_LABELS]
    parts = [
        f"<p>币种：{escape(data['currency'])}</p>",
        "<h3>用料</h3>",
        table(["板材", "厚 mm", "张数", "大板面积 m²", "板件面积 m²", "锯缝 m²", "余料 m²", "利用率"], usage_rows),
        "<h3>报价明细</h3>",
        table(["类别", "项目", "数量", "单位", "单价", "金额"], line_rows),
        "<h3>合计</h3>",
        table(["项目", "金额"], total_rows),
    ]
    if data["missing_hardware"]:
        parts.append(f'<p class="note">缺少以下五金报价，金额不完整：{escape("、".join(data["missing_hardware"]))}</p>')
    return "".join(parts)


def furniture_report_sections(ctx: RunContext) -> list[ReportSection]:
    return [
        _section("overview", "设计概览", lambda: _overview(ctx)),
        _section("cutlist", "板件清单", lambda: _cutlist(ctx)) if "panels" in ctx.data else _not_generated("cutlist", "板件清单"),
        _section("nesting", "排版图", lambda: _nesting(ctx)) if "nesting" in ctx.data else _not_generated("nesting", "排版图"),
        _section("quote", "用料与报价", lambda: _quote(ctx)) if "quote" in ctx.data else _not_generated("quote", "用料与报价"),
    ]
