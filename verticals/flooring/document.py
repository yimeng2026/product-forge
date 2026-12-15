"""地板/木饰面 Word 交付文档。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.images import render_sheet_png
from core.fab.word import WordDocument
from core.pipeline import Document, RunContext

from .images import render_item_overview
from .model import CATEGORY_SPEC, Item

NOTE = "示意图，非渲染效果图"


def build_product_document(ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
    items: Sequence[Item] = ctx.require("items")[0]
    nesting: Mapping[str, Any] = ctx.require("nesting")[0]
    quote: Mapping[str, Any] = ctx.require("quote")[0]

    document = WordDocument()
    _cover(document, ctx, evidence, items)
    _overview(document, ctx, quote)
    _schematic(document, items)
    _bom(document, items)
    _pattern(document, items)
    _nesting(document, nesting)
    _cost(document, quote)
    _quality(document, evidence)
    _dxf_list(document, evidence)
    return Document(
        name="product.docx",
        role="document",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content=document.save(),
    )


def _cover(document: WordDocument, ctx: RunContext, evidence: Mapping[str, Any], items: Sequence[Item]) -> None:
    document.para()
    document.para(str(ctx.design["project"]["name"]), size=26, bold=True, center=True)
    document.para("地板/木饰面交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"地板/木饰面（{len(items)} 种单件）"],
            [
                "材料",
                "、".join(
                    sorted({f"{item.material.kind} {item.thickness:g} mm {item.material.surface}" for item in items})
                ),
            ],
            ["品类", "、".join(sorted({CATEGORY_SPEC[item.category]["label"] for item in items}))],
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
                ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
                ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["封边条厚", f"{float(process['edge_band_thickness_mm']):g} mm"],
                ["开料速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["开槽速度", f"{float(process['groove_speed_m_per_min']):g} m/min"],
                ["封边速度", f"{float(process['edge_band_speed_m_per_min']):g} m/min"],
                ["UV 效率", f"{float(process['uv_m2_per_hour']):g} m²/h"],
                ["铺装效率", f"{float(process['install_m2_per_hour']):g} m²/h"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "基材", "板厚", "表面", "张数", "板材", "单价"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    row["surface"],
                    row["sheets"],
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    f"{row['price_per_m2']:,.2f} {quote['currency']}/m²",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.6, 2.2, 2.2, 3.0, 1.4, 3.2, 3.0],
        )
        document.para(f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("板条展开示意（橙线为企口/锁扣槽，绿线为封边，蓝线为倒角）", size=10)
        document.picture(
            render_item_overview(items),
            f"{NOTE}：仅表示板条尺寸、开槽与封边位置，不代表表面花色",
            width_cm=16.0,
        )

    document.section("板条与开槽示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "拼花", "基材", "厚", "表面", "单片(mm)", "净片", "订货", "损耗", "面积(m²)", "数量"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.pattern,
                    item.material.kind,
                    f"{item.thickness:g}",
                    item.surface,
                    f"{item.plank_length:.0f}×{item.plank_width:.0f}",
                    item.pieces,
                    item.order_pieces,
                    f"{item.waste_rate:.1%}",
                    f"{item.order_area_m2:.3f}",
                    item.quantity,
                ]
                for item in items
            ],
            widths_cm=[1.0, 2.0, 1.6, 1.4, 1.2, 0.7, 1.6, 2.2, 0.8, 0.8, 0.9, 1.2, 0.8],
            size=7.5,
        )
        document.para("尺寸单位 mm，面积单位 m²。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _pattern(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "拼花", "长宽比", "切角(°)", "企口/锁扣", "开槽(m)", "封边(m)", "UV(m²)", "倒角(m)"],
            [
                [
                    item.id,
                    item.pattern,
                    f"{item.pattern_ratio:.2f}" if item.pattern_ratio else "—",
                    f"{item.pattern_angle:g}" if item.pattern_angle else "—",
                    item.joint,
                    f"{item.groove_length_mm / 1000.0:.2f}",
                    f"{item.edge_band_length_mm / 1000.0:.2f}",
                    f"{item.uv_area_m2:.2f}",
                    f"{item.chamfer_length_mm / 1000.0:.2f}",
                ]
                for item in items
            ],
            widths_cm=[1.2, 1.8, 1.6, 1.4, 1.8, 1.8, 1.8, 1.6, 1.6],
            size=8,
        )
        for item in items:
            if item.pattern in ("herringbone", "chevron"):
                document.para(
                    f"{item.id}：{item.pattern} 板长宽比 {item.pattern_ratio:.2f}，切角 {item.pattern_angle:g}°，"
                    f"含损耗订货 {item.order_pieces} 片。",
                    size=8.5,
                    color=(71, 85, 105),
                )
            if item.category == "stair_tread":
                document.para(
                    f"{item.id}：踏面深 {item.tread_depth:g} mm，鼻线 {item.nosing:g} mm，"
                    f"防滑槽 {item.anti_slip_grooves} 道、间距 {item.groove_spacing:g} mm。",
                    size=8.5,
                    color=(71, 85, 105),
                )

    document.section("铺装与拼花", body)


def _nesting(document: WordDocument, nesting: Mapping[str, Any]) -> None:
    def body() -> None:
        for sheet in nesting["sheets"]:
            png = render_sheet_png(
                sheet, trim_mm=float(nesting["trim_mm"]), title=f"{sheet['sheet_id']}　{sheet['material_name']}"
            )
            document.picture(png, f"{sheet['sheet_id']}：{sheet['material_name']}，{len(sheet['placements'])} 件", width_cm=16.0)
        if not nesting["sheets"]:
            document.para("本次没有排版结果。")

    document.section("排版图", body)


def _cost(document: WordDocument, quote: Mapping[str, Any]) -> None:
    def body() -> None:
        document.table(
            ["项目", "说明", "数量", "单位", "单价", "金额"],
            [
                [line["label"], line["detail"], f"{line['quantity']:,.2f}", line["unit"], f"{line['unit_price']:,.2f}", f"{line['amount']:,.2f}"]
                for line in quote["lines"]
            ]
            + [
                ["", "", "", "", "直接成本", f"{quote['direct_cost']:,.2f}"],
                ["", "", "", "", "管理费", f"{quote['overhead']:,.2f}"],
                ["", "", "", "", "毛利", f"{quote['margin']:,.2f}"],
                ["", "", "", "", "税", f"{quote['tax']:,.2f}"],
                ["", "", "", "", "合计", f"{quote['total']:,.2f}"],
            ],
            widths_cm=[3.2, 5.6, 2.0, 1.2, 2.4, 2.6],
            size=8.5,
        )
        hours = quote["process_hours"]
        document.para(
            f"工艺工时：开料 {hours['cut']:.2f} h、开槽 {hours['groove']:.2f} h、"
            f"封边 {hours['edge_band']:.2f} h、UV {hours['uv']:.2f} h、"
            f"倒角 {hours['chamfer']:.2f} h、铺装 {hours['assembly']:.2f} h。",
            size=9,
            color=(71, 85, 105),
        )

    document.section("成本拆分", body)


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
            f"输入摘要 {str(input_info.get('sha256', ''))[:16]}…，规则包 {rule_pack.get('id', '')} {rule_pack.get('version', '')}"
            f"（内容摘要 {str(rule_pack.get('sha256', ''))[:16]}…）",
            size=8.5,
            color=(71, 85, 105),
        )

    document.section("质量与证据摘要", body)


def _dxf_list(document: WordDocument, evidence: Mapping[str, Any]) -> None:
    def body() -> None:
        rows = [
            [artifact["name"], artifact["role"], f"{artifact['bytes']:,}", artifact["sha256"][:16] + "…"]
            for artifact in evidence.get("artifacts", [])
            if artifact["name"].endswith(".dxf")
        ]
        if rows:
            document.table(["文件", "用途", "字节", "摘要"], rows, widths_cm=[4.0, 3.0, 3.0, 7.0], size=8)
        else:
            document.para("本次没有生成 DXF。")

    document.section("DXF 文件清单", body)
