"""木门/定制门 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def wooddoor_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["下料部件", sum(len(item.parts) * item.quantity for item in items)],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.thickness:g} mm" for item in items}))],
            ["门缝", f"{float(process['door_gap_mm']):g} mm"],
            ["封边修边余量", f"{float(process['edge_trim_mm']):g} mm"],
            ["排版间距", f"{float(process['spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("wooddoor-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "wooddoor-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "材料", "厚", "洞口(mm)", "部件", "展开(m²)", "封边(m)", "五金", "数量", "单重(kg)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.material.kind),
                            f"{item.thickness:g}",
                            f"{item.width:.0f}×{item.height:.0f}",
                            len(item.parts),
                            f"{item.flat_area_m2:.3f}",
                            f"{item.edge_length_mm / 1000.0:.2f}",
                            item.hardware_sets,
                            item.quantity,
                            f"{item.weight_kg:.2f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        parts = [
            [escape(part.id), escape(item.name), escape(part.role), f"{part.length:.0f}×{part.width:.0f}", f"{part.area_m2:.3f}"]
            for item in items
            for part in item.parts
        ]
        sections.append(ReportSection("wooddoor-parts", "下料部件", table(["部件", "单件", "用途", "尺寸(mm)", "面积(m²)"], parts)))

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("wooddoor-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("wooddoor-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
