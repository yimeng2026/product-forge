"""包装/纸箱 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import KIND_LABEL, Item


def packaging_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["纸板", "、".join(sorted({item.material.label for item in items}))],
            ["模切刀缝", f"{float(process['die_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("packaging-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "packaging-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "纸种", "楞型", "克重", "展开(mm)", "压痕", "印刷", "数量", "单重(kg)", "承重(kg)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(item.label),
                            escape(KIND_LABEL.get(item.material.kind, item.material.kind)),
                            item.material.flute or "—",
                            f"{item.material.grammage:g}",
                            f"{item.blank_width:.0f}×{item.blank_height:.0f}",
                            len(item.creases),
                            f"{item.print_colors}C" if item.print_colors else "—",
                            item.quantity,
                            f"{item.weight_kg:.3f}",
                            f"{item.load_capacity_kg():.1f}" if item.material.flute else "—",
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
        sections.append(ReportSection("packaging-nesting", "排版", table(["纸板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("packaging-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
