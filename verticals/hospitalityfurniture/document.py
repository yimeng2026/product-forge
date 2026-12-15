"""酒店家具 Word 交付文档。"""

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
    _engineering(document, items)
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
    document.para("酒店家具交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"酒店家具（{len(items)} 种单件）"],
            ["柜体", "、".join(sorted({f"{item.body.kind} {item.body.thickness:g} mm" for item in items}))],
            ["门板", "、".join(sorted({f"{item.door.kind} {item.door.thickness:g} mm" for item in items}))],
            ["台面", "、".join(sorted({f"{item.top.kind} {item.top.thickness:g} mm" for item in items if item.top})) or "—"],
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
                ["门缝", f"{float(process['door_gap_mm']):g} mm"],
                ["开料速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["封边速度", f"{float(process['edge_m_per_min']):g} m/min"],
                ["CNC 钻孔", f"{float(process['cnc_minutes_per_hole']):g} min/孔"],
                ["贴面效率", f"{float(process['laminate_m2_per_hour']):g} m²/h"],
                ["油漆效率", f"{float(process['paint_m2_per_hour']):g} m²/h"],
                ["组装", f"{float(process['assembly_minutes_per_item']):g} min/件"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "类型", "厚度", "板材", "单位", "单价", "板重"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    row["unit"],
                    f"{row['unit_price']:,.2f} {quote['currency']}/{row['unit']}",
                    f"{row['sheet_weight_kg']:,.2f} kg",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.2, 2.4, 2.2, 3.2, 1.4, 3.2, 2.4],
        )
        totals = quote["totals"]
        document.para(
            f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件；"
            f"板材 {totals['board_area_m2']:.2f} m²、人造石 {totals['solid_surface_area_m2']:.2f} m²、"
            f"饰面 {totals['veneer_area_m2']:.2f} m²、不锈钢 {totals['stainless_weight_kg']:.2f} kg。",
            size=9,
            color=(71, 85, 105),
        )

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("多材料下料示意（蓝线为封边边，红框为洗手盆开孔，绿圈为五金孔/盆孔/管孔）", size=10)
        document.picture(render_item_overview(items), f"{NOTE}：仅表示下料部件与开孔位置，不代表外观效果", width_cm=16.0)

    document.section("下料与饰面示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "柜体", "厚", "门板", "台面", "尺寸(mm)", "部件", "板材(m²)", "人造石(m²)", "饰面(m²)", "数量", "单重"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.body.kind,
                    f"{item.body.thickness:g}",
                    item.door.kind,
                    item.top.kind if item.top else "—",
                    f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                    len(item.parts),
                    f"{item.board_area_m2:.3f}",
                    f"{item.solid_surface_area_m2:.3f}",
                    f"{item.veneer_area_m2:.3f}",
                    item.quantity,
                    f"{item.weight_kg:.2f}",
                ]
                for item in items
            ],
            widths_cm=[1.0, 1.8, 1.5, 1.3, 0.7, 1.3, 1.3, 2.5, 0.8, 1.2, 1.2, 1.1, 0.8, 1.0],
            size=7.5,
        )
        document.para("尺寸单位 mm，单重单位 kg。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _engineering(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "耐磨(转)", "耐污", "离地", "防潮", "铰链(声明/需求)", "滑轨", "行李架承载", "盆孔边距", "盆孔占比"],
            [
                [
                    item.id,
                    item.abrasion_cycles,
                    item.stain_grade,
                    f"{item.ground_clearance:g} mm",
                    item.moisture_class,
                    f"{item.hinge_count}/{item.required_hinge_count}",
                    f"{item.slide_length:g} mm" if item.drawer_count else "—",
                    f"{item.rack.capacity_kg:.1f} kg" if item.rack else "—",
                    f"{item.basin_margin_mm:.0f} mm" if item.basin else "—",
                    f"{item.basin_area_ratio:.1%}" if item.basin else "—",
                ]
                for item in items
            ],
            widths_cm=[1.0, 1.3, 0.9, 1.3, 1.0, 1.7, 1.4, 1.7, 1.4, 1.3],
            size=8,
        )
        for item in items:
            if item.rack is not None:
                rack = item.rack
                document.para(
                    f"{item.id}：管径 Ø{rack.tube_diameter:.0f}×{rack.tube_wall:g} mm × {rack.tube_count} 根，跨距 "
                    f"{rack.span:.0f} mm，简支梁挠度 {rack.deflection:.2f} mm（限值 {rack.deflection_limit:.2f} mm），"
                    f"按 L/300 反算承载 {rack.capacity_kg:.1f} kg，额定载荷 {rack.rated_load_kg:.0f} kg。",
                    size=8.5,
                    color=(71, 85, 105),
                )
            if item.basin is not None:
                document.para(
                    f"{item.id}：人造石台面 {item.top.thickness:g} mm，挡水 "
                    f"{item.part('backsplash').width:g} mm，盆孔 {item.basin.width:.0f}×{item.basin.height:.0f} mm，"
                    f"到台面边净距 {item.basin_margin_mm:.0f} mm，开孔占比 {item.basin_area_ratio:.1%}。",
                    size=8.5,
                    color=(71, 85, 105),
                )

    document.section("结构与承重校核", body)


def _nesting(document: WordDocument, nesting: Mapping[str, Any]) -> None:
    def body() -> None:
        for sheet in nesting["sheets"]:
            png = render_sheet_png(sheet, trim_mm=float(nesting["trim_mm"]), title=f"{sheet['sheet_id']}　{sheet['material_name']}")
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
            f"工艺工时：开料 {hours['cut']:.2f} h、封边 {hours['edge']:.2f} h、CNC {hours['cnc']:.2f} h、"
            f"贴面 {hours['laminate']:.2f} h、油漆 {hours['paint']:.2f} h、组装 {hours['assembly']:.2f} h。",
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
