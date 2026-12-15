"""养老家具 Word 交付文档。"""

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
    _safety(document, items)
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
    document.para("养老家具交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"养老家具（{len(items)} 种单件）"],
            ["品类", "、".join(sorted({CATEGORY_SPEC[item.category]["label"] for item in items}))],
            ["材料", "、".join(sorted({material.name for item in items for material in item.materials}))],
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
                ["封边条厚度", f"{float(process['edge_band_thickness_mm']):g} mm"],
                ["开料速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["封边速度", f"{float(process['edge_band_speed_m_per_min']):g} m/min"],
                ["CNC 钻孔", f"{float(process['cnc_seconds_per_hole']):g} s/孔"],
                ["组装", f"{float(process['assembly_minutes_per_part']):g} min/部件"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "类型", "板厚", "表面", "释放等级", "板材", "单价"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    row["finish"],
                    row["emission_grade"],
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    f"{row['price_per_m2']:,.2f} {quote['currency']}/m²",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.4, 2.6, 1.8, 2.2, 1.8, 3.0, 2.8],
        )
        document.para(
            f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。",
            size=9,
            color=(71, 85, 105),
        )

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("部件下料示意（橙线为封边边，红框为台面开孔，绿圈为排水/走线孔，蓝圈为拉手/铰链孔）", size=10)
        document.picture(
            render_item_overview(items),
            f"{NOTE}：仅表示下料部件、封边与开孔位置，不代表外观效果",
            width_cm=16.0,
        )

    document.section("部件与下料示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "结构", "主材", "厚", "尺寸(mm)", "台面高", "部件", "片数", "环保板(m²)", "防潮板(m²)", "人造石(m²)", "铝(m)", "单重", "数量"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.structure,
                    item.material.kind,
                    f"{item.thickness:g}",
                    f"{item.width:.0f}×{item.depth:.0f}×{item.height:.0f}",
                    f"{item.worktop_height:.0f}",
                    item.part_count,
                    item.piece_count,
                    f"{item.eco_area_m2:.3f}",
                    f"{item.moisture_area_m2:.3f}",
                    f"{item.stone_area_m2:.3f}",
                    f"{item.aluminum_length_m:.2f}",
                    f"{item.weight_kg:.2f}",
                    item.quantity,
                ]
                for item in items
            ],
            widths_cm=[0.9, 1.6, 1.3, 1.1, 1.3, 0.6, 2.2, 0.9, 0.7, 0.7, 1.1, 1.1, 1.1, 0.8, 0.9, 0.8],
            size=7.5,
        )
        document.para("尺寸单位 mm，重量单位 kg，铝型材按米计。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _safety(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "圆角", "台面前缘", "门缝", "抽屉间隙", "拉手", "开门力", "铰链/需要", "层载/单层", "整柜承载", "踢脚内缩", "离地"],
            [
                [
                    item.id,
                    f"{item.corner_radius:g} mm",
                    f"{item.top_front_radius:g} mm" if item.part("worktop") is not None else "—",
                    f"{item.door_gap:g} mm" if item.door_count else "—",
                    f"{item.drawer_gap:g} mm" if item.drawer_count else "—",
                    f"{item.handle_type} {item.handle_length:g}" if item.handle_type != "none" else "—",
                    f"{item.opening_force:g} N" if item.door_count + item.drawer_count else "—",
                    f"{item.hinge_count}/{item.required_hinges}" if item.door_count else "—",
                    f"{item.shelf_load_kg:g}/{item.shelf_capacity_kg:g} kg" if item.shelf_count else "—",
                    f"{item.cabinet_capacity_kg:g} kg" if item.shelf_count else "—",
                    f"{item.plinth_recess:g} mm" if item.structure == "carcass" else "—",
                    f"{item.floor_clearance:g} mm" if item.structure == "carcass" else "—",
                ]
                for item in items
            ],
            widths_cm=[0.9, 1.2, 1.2, 1.0, 1.2, 1.8, 1.1, 1.3, 1.6, 1.3, 1.2, 1.0],
            size=7.5,
        )
        for item in items:
            rail = item.handrail
            if rail is None:
                continue
            document.para(
                f"{item.id}：扶手高 {rail.height:g} mm、⌀{rail.diameter:g} mm、离墙 {rail.wall_gap:g} mm、"
                f"{rail.support_count} 个{'立柱' if rail.mounted == 'post' else '支座'}，跨距 {rail.span:.0f} mm，"
                f"100 kg 集中力下挠度 {rail.deflection_mm:.2f} mm（限值 {rail.deflection_limit_mm:.2f} mm），"
                f"额定承载 {rail.rated_load_kn:g} kN，型材 {rail.mass_per_m:.2f} kg/m。",
                size=8.5,
                color=(71, 85, 105),
            )

    document.section("适老安全校核", body)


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
            f"工艺工时：开料 {hours['cut']:.2f} h、封边 {hours['edge_band']:.2f} h、"
            f"CNC {hours['cnc']:.2f} h、组装 {hours['assembly']:.2f} h。",
            size=9,
            color=(71, 85, 105),
        )

    document.section("成本拆分", body)


def _quality(document: WordDocument, evidence: Mapping[str, Any]) -> None:
    def body() -> None:
        checks = evidence.get("checks", [])
        failed_checks = [check for check in checks if check["status"] == "FAIL"]
        document.para(
            f"判定：{evidence.get('verdict', '')}（共 {len(checks)} 项检查，未通过 {len(failed_checks)} 项）", size=10
        )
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
            color=(107, 114, 128),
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
