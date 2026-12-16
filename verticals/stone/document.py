"""石材/玻璃 Word 交付文档：封面、概览、示意图、BOM、排版图、成本、证据、DXF 清单。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.word import WordDocument, add_cost_section, add_dxf_list_section, add_nesting_section
from core.pipeline import Document, RunContext

from .images import render_piece_overview
from .model import Piece

NOTE = "示意图，非渲染效果图"


def build_product_document(ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
    pieces: Sequence[Piece] = ctx.require("pieces")[0]
    nesting: Mapping[str, Any] = ctx.require("nesting")[0]
    quote: Mapping[str, Any] = ctx.require("quote")[0]

    document = WordDocument()
    _cover(document, ctx, evidence, pieces)
    _overview(document, ctx, quote)
    _schematic(document, pieces)
    _bom(document, pieces)
    add_nesting_section(document, nesting)
    _cost(document, quote)
    _quality(document, evidence)
    add_dxf_list_section(document, evidence)
    return Document(
        name="product.docx",
        role="document",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content=document.save(),
    )


def _cover(document: WordDocument, ctx: RunContext, evidence: Mapping[str, Any], pieces: Sequence[Piece]) -> None:
    document.para()
    document.para(str(ctx.design["project"]["name"]), size=26, bold=True, center=True)
    document.para("石材/玻璃交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"石材/玻璃（{len(pieces)} 种单件）"],
            ["材料", "、".join(sorted({f"{piece.material.kind} {piece.material.thickness:g} mm" for piece in pieces}))],
            ["规则包", f"{ctx.rule_pack.id} {ctx.rule_pack.version}（启用 {ctx.rule_pack.enabled_count} 条）"],
            ["运行", ctx.run_id],
            ["判定", evidence.get("verdict", "")],
            ["生成时间", ctx.created_at],
        ],
        widths_cm=[4.0, 12.0],
    )


def _overview(document: WordDocument, ctx: RunContext, quote: Mapping[str, Any]) -> None:
    def body() -> None:
        process = ctx.design["process"]
        document.table(
            ["工艺参数", "取值"],
            [
                ["刀缝", f"{float(process['blade_kerf_mm']):g} mm"],
                ["排版间距", f"{float(process['spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["切割速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["磨边工时", f"{float(process['polish_minutes_per_m']):g} min/m"],
                ["倒角工时", f"{float(process['chamfer_minutes_per_m']):g} min/m"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "类型", "厚度", "板材", "单价", "板重"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    f"{row['price_per_m2']:,.2f} {quote['currency']}/m²",
                    f"{row['weight_kg']:,.2f} kg",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.4, 2.4, 2.4, 3.4, 3.6, 2.6],
        )
        document.para(f"共 {sum(piece.quantity for piece in quote['pieces'])} 件，{len(quote['pieces'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _schematic(document: WordDocument, pieces: Sequence[Piece]) -> None:
    def body() -> None:
        document.para("单件平面示意（蓝线为磨边边，红框为开孔，绿圈为圆孔）", size=10)
        document.picture(render_piece_overview(pieces), f"{NOTE}：仅表示平面与开孔位置，不代表纹理与外观", width_cm=16.0)

    document.section("平面与开孔示意", body)


def _bom(document: WordDocument, pieces: Sequence[Piece]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "材料", "厚", "尺寸(mm)", "面积", "边缘", "开孔", "倒角", "数量", "单重"],
            [
                [
                    piece.id,
                    piece.name,
                    piece.material.kind,
                    f"{piece.material.thickness:g}",
                    f"{piece.width:.0f}×{piece.height:.0f}",
                    f"{piece.area_m2:.2f}",
                    piece.edge_profile if piece.profiled_edges else "—",
                    f"{len(piece.cutouts)}孔{len(piece.holes)}",
                    f"{len(piece.chamfers)}",
                    piece.quantity,
                    f"{piece.weight_kg:.1f}",
                ]
                for piece in pieces
            ],
            widths_cm=[1.2, 2.6, 1.6, 0.9, 2.8, 1.3, 1.8, 1.6, 1.0, 1.0, 1.4],
            size=8.5,
        )
        document.para("面积单位 m²，单重单位 kg，尺寸单位 mm。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _cost(document: WordDocument, quote: Mapping[str, Any]) -> None:
    hours = quote["process_hours"]
    add_cost_section(
        document,
        quote,
        hours_note=f"工艺工时：切割 {hours['cut']:.2f} h、磨边 {hours['polish']:.2f} h、倒角 {hours['chamfer']:.2f} h。"
    )


def _quality(document: WordDocument, evidence: Mapping[str, Any]) -> None:
    def body() -> None:
        checks = evidence.get("checks", [])
        failed_checks = [check for check in checks if check["status"] == "FAIL"]
        document.para(f"判定：{evidence.get('verdict', '')}（共 {len(checks)} 项检查，未通过 {len(failed_checks)} 项）", size=10)
        rows = [
            [check["id"], check["kind"], check["severity"], check["status"], check["message"][:60]]
            for check in checks[:60]
            if check["status"] != "PASS" or check["kind"] in ("rule", "gate")
        ]
        if rows:
            document.table(["检查项", "类型", "严重度", "状态", "说明"], rows, widths_cm=[4.4, 2.2, 1.8, 2.2, 6.4], size=8)
        else:
            document.para("全部检查通过。")
        input_info = evidence.get("input", {})
        rule_pack = evidence.get("rule_pack", {})
        document.para(
            f"输入摘要 {str(input_info.get('sha256', ''))[:16]}…，规则包 {rule_pack.get('id', '')} {rule_pack.get('version', '')} "
            f"（内容摘要 {str(rule_pack.get('sha256', ''))[:16]}…）",
            size=8.5,
            color=(71, 85, 105),
        )

    document.section("质量与证据摘要", body)
