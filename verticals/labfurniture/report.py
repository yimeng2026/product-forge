"""实验室家具 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def labfurniture_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["台面", "、".join(sorted({f"{item.worktop_kind} {item.worktop_thickness:g} mm" for item in items if item.worktop}))],
            ["柜体", "、".join(sorted({f"{item.body_kind} {item.body_thickness:g} mm" for item in items if item.body}))],
            ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("labfurniture-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "labfurniture-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "台面", "台面厚", "柜体", "介质", "尺寸(mm)", "部件", "数量"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.worktop_kind),
                            f"{item.worktop_thickness:g}",
                            escape(item.body_kind),
                            escape(item.medium),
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
                "labfurniture-engineering",
                "台面与排风校核",
                table(
                    ["编号", "台面", "载荷(kg/m²)", "承载(kg/m²)", "水电孔", "面风速(m/s)", "管径(mm)", "管内风速(m/s)", "层板"],
                    [
                        [
                            escape(item.id),
                            escape(item.worktop_kind),
                            f"{item.load_kg_m2:g}",
                            f"{_capacity(item):.0f}",
                            item.utility_count,
                            f"{item.face_velocity:.3f}" if item.airflow else "—",
                            f"{item.airflow.duct_diameter:.1f}" if item.airflow else "—",
                            f"{item.duct_velocity:.2f}" if item.airflow else "—",
                            item.shelf_layers,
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
        sections.append(ReportSection("labfurniture-parts", "下料部件", table(["部件", "单件", "用途", "尺寸(mm)", "面积(m²)"], parts)))

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("labfurniture-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("labfurniture-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections


def _capacity(item: Item) -> float:
    from .model import worktop_capacity

    return worktop_capacity(item.worktop_kind, item.worktop_thickness) if item.worktop else 0.0
