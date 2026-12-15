"""办公家具 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def officefurniture_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["板材面积", f"{sum(item.board_area_m2 * item.quantity for item in items):.3f} m²"],
            ["钢件重量", f"{sum(item.steel_weight_kg * item.quantity for item in items):.2f} kg"],
            ["布艺面积", f"{sum(item.fabric_area_m2 * item.quantity for item in items):.3f} m²"],
            ["铝型材", f"{sum(item.aluminum_length_m * item.quantity for item in items):.2f} m"],
            ["品类", "、".join(sorted({CATEGORY_SPEC[item.category]["label"] for item in items}))],
            ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
            ["封边条厚", f"{float(process['edge_band_thickness_mm']):g} mm"],
        ]
        sections.append(ReportSection("officefurniture-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "officefurniture-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "结构", "类型", "厚度", "防火", "尺寸(mm)", "部件", "孔", "重量(kg)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.structure),
                            escape(item.material.kind),
                            f"{item.thickness:g}",
                            escape(item.fire_rating),
                            f"{item.width:.0f}×{item.depth:.0f}×{item.height:.0f}",
                            len(item.parts),
                            item.hole_count,
                            f"{item.weight_kg:.2f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "officefurniture-ergonomics",
                "人体工学与承载",
                table(
                    ["编号", "净高(mm)", "净宽(mm)", "净深(mm)", "走线孔", "屏风模块", "层板", "层板承载(kg)", "整柜承载(kg)"],
                    [
                        [
                            escape(item.id),
                            f"{item.knee_clearance_height:.0f}" if item.structure in ("desk", "workstation") else "—",
                            f"{item.knee_clearance_width:.0f}" if item.structure in ("desk", "workstation") else "—",
                            f"{item.knee_clearance_depth:.0f}" if item.structure in ("desk", "workstation") else "—",
                            item.cable_hole_count if item.structure in ("desk", "workstation") else "—",
                            f"{item.module_count}×{item.module_width:.0f}" if item.module_count else "—",
                            item.shelf_count or "—",
                            f"{item.shelf_capacity_kg:g}" if item.shelf_capacity_kg else "—",
                            f"{item.cabinet_capacity_kg:g}" if item.cabinet_capacity_kg else "—",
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
                escape(part.kind),
                f"{part.length:.0f}×{part.width:.0f}",
                part.quantity,
                f"{part.area_m2:.3f}",
            ]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection(
                "officefurniture-parts",
                "下料部件",
                table(["部件", "单件", "用途", "类型", "尺寸(mm)", "片数", "面积(m²)"], parts),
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
        sections.append(ReportSection("officefurniture-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(
            ReportSection("officefurniture-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote"))
        )

    return sections
