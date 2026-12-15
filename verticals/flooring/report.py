"""地板/木饰面 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def flooring_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["铺装面积", f"{sum(item.total_coverage_m2 for item in items):.2f} m²"],
            ["订货片数", sum(item.order_pieces * item.quantity for item in items)],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.thickness:g} mm {item.surface}" for item in items}))],
            ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
            ["封边条厚", f"{float(process['edge_band_thickness_mm']):g} mm"],
        ]
        sections.append(ReportSection("flooring-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "flooring-items",
                "单件与铺装清单",
                table(
                    ["编号", "名称", "品类", "拼花", "基材", "板厚", "表面", "单片(mm)", "净片", "订货", "损耗", "面积(m²)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.pattern),
                            escape(item.material.kind),
                            f"{item.thickness:g}",
                            escape(item.surface),
                            f"{item.plank_length:.0f}×{item.plank_width:.0f}",
                            item.pieces,
                            item.order_pieces,
                            f"{item.waste_rate:.1%}",
                            f"{item.order_area_m2:.3f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "flooring-process",
                "加工长度与表面",
                table(
                    ["编号", "开料(m)", "开槽(m)", "封边(m)", "UV(m²)", "倒角(m)", "重量(kg)", "部件"],
                    [
                        [
                            escape(item.id),
                            f"{item.cut_length_mm / 1000.0:.2f}",
                            f"{item.groove_length_mm / 1000.0:.2f}",
                            f"{item.edge_band_length_mm / 1000.0:.2f}",
                            f"{item.uv_area_m2:.2f}",
                            f"{item.chamfer_length_mm / 1000.0:.2f}",
                            f"{item.weight_kg:.2f}",
                            len(item.parts),
                        ]
                        for item in items
                    ],
                ),
            )
        )
        parts = [
            [
                escape(part.id),
                escape(item.name),
                escape(part.role),
                f"{part.length:.0f}×{part.width:.0f}",
                part.quantity,
                f"{part.area_m2:.3f}",
            ]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection(
                "flooring-parts", "下料部件", table(["部件", "单件", "用途", "尺寸(mm)", "片数", "面积(m²)"], parts)
            )
        )

    if nesting.get("sheets"):
        rows = [
            [
                escape(sheet["sheet_id"]),
                escape(sheet["material_name"]),
                f"{sheet['length_mm']:g}×{sheet['width_mm']:g}",
                len(sheet["placements"]),
            ]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("flooring-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("flooring-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
