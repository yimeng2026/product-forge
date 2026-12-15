"""养老家具 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def seniorfurniture_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["下料部件", sum(item.piece_count * item.quantity for item in items)],
            ["材料", "、".join(sorted({f"{material.name}" for item in items for material in item.materials}))],
            ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
            ["封边条", f"{float(process['edge_band_thickness_mm']):g} mm"],
        ]
        sections.append(ReportSection("seniorfurniture-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "seniorfurniture-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "结构", "主材", "板厚", "尺寸(mm)", "台面高", "部件", "片数", "单重(kg)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.structure),
                            escape(item.material.kind),
                            f"{item.thickness:g}",
                            f"{item.width:.0f}×{item.depth:.0f}×{item.height:.0f}",
                            f"{item.worktop_height:.0f}",
                            item.part_count,
                            item.piece_count,
                            f"{item.weight_kg:.2f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "seniorfurniture-safety",
                "适老安全校核",
                table(
                    ["编号", "圆角(mm)", "门缝(mm)", "抽屉间隙(mm)", "拉手", "开门力(N)", "铰链", "层载(kg)", "整柜承载(kg)", "扶手"],
                    [
                        [
                            escape(item.id),
                            f"{item.corner_radius:g}",
                            f"{item.door_gap:g}" if item.door_count else "—",
                            f"{item.drawer_gap:g}" if item.drawer_count else "—",
                            escape(item.handle_type),
                            f"{item.opening_force:g}" if item.door_count + item.drawer_count else "—",
                            item.hinge_count if item.door_count else "—",
                            f"{item.shelf_load_kg:g}" if item.shelf_count else "—",
                            f"{item.cabinet_capacity_kg:g}" if item.shelf_count else "—",
                            (
                                f"高 {item.handrail.height:.0f} / ⌀{item.handrail.diameter:g} / 挠度 {item.handrail.deflection_mm:.2f} mm"
                                if item.handrail is not None
                                else "—"
                            ),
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
                escape(part.material_id),
                f"{part.length:.0f}×{part.width:.0f}",
                part.quantity,
                f"{part.area_m2:.3f}",
            ]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection(
                "seniorfurniture-parts",
                "下料部件",
                table(["部件", "单件", "用途", "材料", "尺寸(mm)", "片数", "面积(m²)"], parts),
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
        sections.append(
            ReportSection("seniorfurniture-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows))
        )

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
            ReportSection("seniorfurniture-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote"))
        )

    return sections
