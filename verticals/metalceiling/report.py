"""金属吊顶/墙面 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def metalceiling_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    items: Sequence[Item] = ctx.data.get("items") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if items:
        process = ctx.design["process"]
        rows = [
            ["项目", escape(ctx.design["project"]["name"])],
            ["单件种类", len(items)],
            ["单件总数", sum(item.quantity for item in items)],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.thickness:g} mm" for item in items}))],
            ["涂层", "、".join(sorted({item.coating for item in items}))],
            ["激光割缝", f"{float(process['laser_kerf_mm']):g} mm"],
            ["板缝", f"{float(process['panel_gap_mm']):g} mm"],
            ["排版间距", f"{float(process['spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("metalceiling-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "metalceiling-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "材料", "板厚", "展开(mm)", "折边", "孔", "涂层", "龙骨间距", "数量", "单重(kg)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.material.kind),
                            f"{item.thickness:g}",
                            f"{item.flat_width:.0f}×{item.flat_height:.0f}",
                            len(item.bends),
                            len(item.holes),
                            escape(item.coating),
                            f"{item.keel_spacing:g}",
                            item.quantity,
                            f"{item.weight_kg:.2f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("metalceiling-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

    if quote:
        rows = [
            [escape(line["label"]), escape(line.get("detail", "")), f"{line['quantity']:g}", line["unit"], f"{line['amount']:,.2f}"]
            for line in quote["lines"]
        ]
        rows += [
            ["", "直接成本", "", "", f"{quote['direct_cost']:,.2f}"],
            ["", "管理费", "", "", f"{quote['overhead']:,.2f}"],
            ["", "毛利", "", "", f"{quote['margin']:,.2f}"],
            ["", "税", "", "", f"{quote['tax']:,.2f}"],
            ["", "合计", "", "", f"<strong>{quote['total']:,.2f} {escape(quote['currency'])}</strong>"],
        ]
        sections.append(ReportSection("metalceiling-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
