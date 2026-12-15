"""展陈/展台 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def exhibition_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    items: Sequence[Item] = ctx.data.get("items") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if items:
        venue = ctx.design["venue"]
        process = ctx.design["process"]
        rows = [
            ["项目", escape(ctx.design["project"]["name"])],
            ["单件种类", len(items)],
            ["单件总数", sum(item.quantity for item in items)],
            ["面材模块", sum(item.module_count * item.quantity for item in items)],
            ["通道宽度", f"{float(venue['aisle_width_mm']):g} mm"],
            ["标准展位柱网", f"{float(venue['booth_grid_mm']):g} mm"],
            ["场馆净高", f"{float(venue['ceiling_height_mm']):g} mm"],
            ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
            ["边料", f"{float(process['trim_mm']):g} mm"],
        ]
        sections.append(ReportSection("exhibition-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "exhibition-items",
                "单件与拆装模块",
                table(
                    ["编号", "名称", "品类", "结构", "尺寸(mm)", "系列", "连接", "复用", "模块", "模块上限(mm)", "数量"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            escape(item.structure),
                            f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                            escape(item.frame_series),
                            escape(item.connection),
                            item.reuse_cycles,
                            item.module_count,
                            f"{item.module_max_mm:g}",
                            item.quantity,
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "exhibition-structure",
                "结构与物理校核",
                table(
                    ["编号", "型材(m)", "连接件", "连接件荷载(kg)", "自重(kg)", "配重(kg)", "高宽比", "功率(W)", "温升(K)", "挠度(mm)", "挠度限值(mm)"],
                    [
                        [
                            escape(item.id),
                            f"{item.frame_length_m:.2f}",
                            item.connector_count,
                            f"{item.connector_load_kg:.2f}",
                            f"{item.self_weight_kg:.2f}",
                            f"{item.ballast_kg:.2f}",
                            f"{item.aspect_ratio:.2f}",
                            f"{item.power_w:.1f}",
                            f"{item.temp_rise_k:.1f}",
                            f"{item.deflection_mm:.2f}",
                            f"{item.deflection_limit_mm:.2f}",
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
                f"{part.parent_length:.0f}×{part.parent_width:.0f}",
                f"{part.area_m2:.3f}",
            ]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection("exhibition-parts", "下料模块", table(["模块", "单件", "用途", "尺寸(mm)", "整板(mm)", "面积(m²)"], parts))
        )
        usages = [
            [
                escape(usage.material.name),
                escape(item.name),
                escape(usage.material.kind),
                f"{usage.quantity:.4f}",
                usage.material.unit,
                f"{usage.weight_kg:.3f}",
                escape(usage.detail),
            ]
            for item in items
            for usage in item.usages
        ]
        sections.append(
            ReportSection("exhibition-usages", "用料明细", table(["材料", "单件", "种类", "数量", "单位", "重量(kg)", "计算依据"], usages))
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("exhibition-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("exhibition-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
