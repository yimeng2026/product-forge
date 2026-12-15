"""石材/玻璃 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import Piece


def stone_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    pieces: Sequence[Piece] = ctx.data.get("pieces") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if pieces:
        process = ctx.design["process"]
        rows = [
            ["项目", escape(ctx.design["project"]["name"])],
            ["单件种类", len(pieces)],
            ["单件总数", sum(piece.quantity for piece in pieces)],
            ["材料", "、".join(sorted({f"{piece.material.kind} {piece.material.thickness:g} mm" for piece in pieces}))],
            ["刀缝", f"{float(process['blade_kerf_mm']):g} mm"],
            ["排版间距", f"{float(process['spacing_mm']):g} mm"],
        ]
        sections.append(ReportSection("stone-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "stone-pieces",
                "单件清单",
                table(
                    ["编号", "名称", "材料", "厚度", "尺寸(mm)", "面积(m²)", "边缘造型", "开孔", "数量", "单重(kg)"],
                    [
                        [
                            escape(piece.id),
                            escape(piece.name),
                            escape(piece.material.kind),
                            f"{piece.material.thickness:g}",
                            f"{piece.width:.0f}×{piece.height:.0f}",
                            f"{piece.area_m2:.2f}",
                            escape(piece.edge_profile),
                            f"{len(piece.cutouts)}+{len(piece.holes)}",
                            piece.quantity,
                            f"{piece.weight_kg:.1f}",
                        ]
                        for piece in pieces
                    ],
                ),
            )
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("stone-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("stone-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
