"""医疗家具 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def medicalfurniture_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["材料", "、".join(sorted({f"{material.kind} {material.thickness:g} mm" for item in items for material in item.materials}))],
            ["封边条厚度", f"{float(process['edge_band_thickness_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("medicalfurniture-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "medicalfurniture-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "结构", "柜体", "台面", "尺寸(mm)", "部件", "孔", "板(m²)", "钢(m²)", "石(m²)", "铝(m)", "单重(kg)"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.structure),
                            f"{item.body.kind} {item.body.thickness:g}",
                            f"{item.worktop.kind} {item.worktop.thickness:g}" if item.worktop is not None else "—",
                            f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                            len(item.parts),
                            item.hole_count,
                            f"{item.board_area_m2:.3f}",
                            f"{item.steel_area_m2:.3f}",
                            f"{item.stone_area_m2:.3f}",
                            f"{item.aluminum_length_m:.2f}",
                            f"{item.weight_kg:.2f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "medicalfurniture-load",
                "承载、人机与洁净校核",
                table(
                    [
                        "编号",
                        "层板",
                        "单层承载(kg)",
                        "整柜承载(kg)",
                        "台面承载(kg/m²)",
                        "门高(mm)",
                        "铰链",
                        "门缝(mm)",
                        "抽屉缝(mm)",
                        "圆角(mm)",
                        "可视缝隙(mm)",
                    ],
                    [
                        [
                            escape(item.id),
                            item.shelf_count,
                            f"{item.shelf_capacity_kg:.0f}",
                            f"{item.cabinet_capacity_kg:.0f}",
                            f"{item.worktop_capacity_kg_m2:.0f}" if item.worktop is not None else "—",
                            f"{item.door_height_mm:.0f}",
                            item.hinge_count,
                            f"{item.door_gap:g}" if item.door_count else "—",
                            f"{item.drawer_gap:g}" if item.drawer_count else "—",
                            f"{item.corner_radius:g}",
                            f"{item.visible_gap_mm:g}",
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
                part.kind,
                f"{part.length:.0f}×{part.width:.0f}",
                part.quantity,
                f"{part.area_m2:.3f}",
                f"{part.edge_band_length_mm / 1000.0:.2f}",
                f"{part.bend_length_mm / 1000.0:.2f}",
            ]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection(
                "medicalfurniture-parts",
                "下料部件",
                table(["部件", "单件", "用途", "材料", "尺寸(mm)", "片数", "面积(m²)", "封边(m)", "折弯(m)"], parts),
            )
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("medicalfurniture-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("medicalfurniture-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
