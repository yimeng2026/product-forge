"""电气成套/配电柜 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def switchgear_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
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
            ["下料板件", sum(len(item.parts) * item.quantity for item in items)],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.thickness:g} mm {item.finish}" for item in items}))],
            ["门缝", f"{float(process['door_gap_mm']):g} mm"],
            ["折弯半径", f"{float(process['bend_radius_mm']):g} mm"],
            ["激光割缝", f"{float(process['laser_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("switchgear-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "switchgear-items",
                "柜体与元件清单",
                table(
                    ["编号", "名称", "品类", "结构", "牌号", "板厚", "表面", "IP", "尺寸(mm)", "元件", "部件"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.structure),
                            escape(item.material.kind),
                            f"{item.thickness:g}",
                            escape(item.finish),
                            escape(item.ip_rating),
                            f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                            item.component_count,
                            len(item.parts),
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "switchgear-electrical",
                "电气与热设计校核",
                table(
                    ["编号", "电压(V)", "间隙(mm)", "爬电(mm)", "铜排(mm²)", "电流(A)", "电流密度(A/mm²)", "温升(K)", "发热(W)", "风机", "支撑"],
                    [
                        [
                            escape(item.id),
                            f"{item.voltage:g}",
                            f"{item.clearance_mm:g}",
                            f"{item.creepage_mm:g}",
                            f"{item.busbar.area_mm2:g}",
                            f"{item.busbar.current:g}",
                            f"{item.busbar.current_density:.2f}",
                            f"{item.busbar.temp_rise_k:.1f}",
                            f"{item.heat_load_w:.0f}",
                            item.fan_count,
                            item.support_count,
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
        sections.append(ReportSection("switchgear-parts", "下料板件", table(["板件", "单件", "用途", "尺寸(mm)", "面积(m²)"], parts)))

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("switchgear-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("switchgear-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
