"""酒店家具 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def hospitalityfurniture_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    items: Sequence[Item] = ctx.data.get("items") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if items:
        process = ctx.design["process"]
        totals = quote.get("totals", {})
        rows = [
            ["项目", escape(ctx.design["project"]["name"])],
            ["单件种类", len(items)],
            ["单件总数", sum(item.quantity for item in items)],
            ["下料部件", sum(len(item.parts) * item.quantity for item in items)],
            ["柜体材料", "、".join(sorted({f"{item.body.kind} {item.body.thickness:g} mm" for item in items}))],
            ["门板材料", "、".join(sorted({f"{item.door.kind} {item.door.thickness:g} mm" for item in items}))],
            ["饰面面积", f"{totals.get('veneer_area_m2', 0):.2f} m²"],
            ["人造石面积", f"{totals.get('solid_surface_area_m2', 0):.2f} m²"],
            ["不锈钢重量", f"{totals.get('stainless_weight_kg', 0):.2f} kg"],
            ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
            ["门缝", f"{float(process['door_gap_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("hospitalityfurniture-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "hospitalityfurniture-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "柜体", "门板", "台面", "饰面", "尺寸(mm)", "部件", "数量"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(f"{item.body.kind} {item.body.thickness:g}"),
                            escape(f"{item.door.kind} {item.door.thickness:g}"),
                            escape(f"{item.top.kind} {item.top.thickness:g}" if item.top else "—"),
                            f"{item.veneer_area_m2:.2f} m²",
                            f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                            len(item.parts),
                            item.quantity,
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "hospitalityfurniture-engineering",
                "结构与五金校核",
                table(
                    ["编号", "耐磨(转)", "耐污", "离地(mm)", "防潮", "铰链", "滑轨(mm)", "行李架承载(kg)", "盆孔边距(mm)", "盆孔占比"],
                    [
                        [
                            escape(item.id),
                            item.abrasion_cycles,
                            item.stain_grade,
                            f"{item.ground_clearance:g}",
                            escape(item.moisture_class),
                            f"{item.hinge_count}/{item.required_hinge_count}",
                            f"{item.slide_length:g}" if item.drawer_count else "—",
                            f"{item.rack.capacity_kg:.1f}" if item.rack else "—",
                            f"{item.basin_margin_mm:.0f}" if item.basin else "—",
                            f"{item.basin_area_ratio:.1%}" if item.basin else "—",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        parts = [
            [escape(part.id), escape(item.name), escape(part.role), escape(part.material_id), f"{part.length:.0f}×{part.width:.0f}", f"{part.area_m2:.3f}", part.veneer_faces]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection(
                "hospitalityfurniture-parts",
                "下料部件",
                table(["部件", "单件", "用途", "材料", "尺寸(mm)", "面积(m²)", "贴面面数"], parts),
            )
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("hospitalityfurniture-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("hospitalityfurniture-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
