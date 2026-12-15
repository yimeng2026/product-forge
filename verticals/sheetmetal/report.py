"""钣金 HTML 报告的附加章节（证据表由平台统一渲染）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import Part


def sheetmetal_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    parts: Sequence[Part] = ctx.data.get("parts") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if parts:
        project = ctx.design["project"]["name"]
        process = ctx.design["process"]
        rows = [
            ["项目", escape(project)],
            ["零件种类", f"{len(parts)}"],
            ["零件总数", f"{sum(part.quantity for part in parts)}"],
            ["材料", "、".join(sorted({f"{p.material.grade} {p.thickness:g} mm" for p in parts}))],
            ["激光割缝", f"{float(process['beam_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("sheetmetal-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "sheetmetal-parts",
                "零件清单",
                table(
                    ["编号", "名称", "材料", "板厚", "展开尺寸", "折弯线", "焊接", "表面", "数量", "单重"],
                    [
                        [
                            escape(part.id),
                            escape(part.name),
                            f"{part.material.grade}",
                            f"{part.thickness:g}",
                            f"{part.flat_width:.0f}×{part.flat_height:.0f}",
                            part.bend_line_count,
                            f"{part.weld_length_mm:.0f}",
                            escape(part.finish),
                            part.quantity,
                            f"{part.weight_kg:.2f}",
                        ]
                        for part in parts
                    ],
                ),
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
        sections.append(ReportSection("sheetmetal-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("sheetmetal-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
