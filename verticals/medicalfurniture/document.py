"""医疗家具 Word 交付文档。"""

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
    _load(document, items)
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
    document.para("医疗家具交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"医疗家具（{len(items)} 种单件）"],
            ["品类", "、".join(sorted({CATEGORY_SPEC[item.category]["label"] for item in items}))],
            [
                "材料",
                "、".join(
                    sorted({f"{material.kind} {material.thickness:g} mm {material.finish}" for item in items for material in item.materials})
                ),
            ],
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
                ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["封边条厚度", f"{float(process['edge_band_thickness_mm']):g} mm"],
                ["开料速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["封边速度", f"{float(process['edge_band_speed_m_per_min']):g} m/min"],
                ["CNC 钻孔", f"{float(process['cnc_seconds_per_hole']):g} s/孔"],
                ["折弯速度", f"{float(process['bend_speed_m_per_min']):g} m/min"],
                ["焊接速度", f"{float(process['weld_speed_m_per_min']):g} m/min"],
                ["组装工时", f"{float(process['assembly_minutes_per_part']):g} min/部件"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "类型", "板厚", "表面", "防火", "板材", "计价", "单价"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    row["finish"],
                    row["fire_rating"],
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    row["pricing_unit"],
                    f"{row['unit_price']:,.2f} {quote['currency']}",
                ]
                for row in quote["materials"]
            ]
            + [
                [row["material_id"], row["kind"], "—", "—", "—", "—", row["unit"], f"{row['unit_price']:,.2f} {quote['currency']}"]
                for row in quote["auxiliary"]
            ],
            widths_cm=[3.0, 2.2, 1.6, 1.8, 1.2, 2.6, 1.4, 3.2],
        )
        document.para(
            f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。",
            size=9,
            color=(71, 85, 105),
        )

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("下料与开孔示意（蓝线为封边边，红框为池体开孔，绿圈为水电孔与五金孔）", size=10)
        document.picture(
            render_item_overview(items),
            f"{NOTE}：仅表示下料部件、封边与开孔位置，不代表外观效果",
            width_cm=16.0,
        )

    document.section("下料与开孔示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "柜体", "台面", "尺寸(mm)", "部件", "板(m²)", "钢(m²)", "钢重", "石(m²)", "铝(m)", "孔", "数量", "单重"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    f"{item.body.kind} {item.body.thickness:g}",
                    f"{item.worktop.kind} {item.worktop.thickness:g}" if item.worktop is not None else "—",
                    f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                    len(item.parts),
                    f"{item.board_area_m2:.3f}",
                    f"{item.steel_area_m2:.3f}",
                    f"{item.steel_weight_kg:.2f}",
                    f"{item.stone_area_m2:.3f}",
                    f"{item.aluminum_length_m:.2f}",
                    item.hole_count,
                    item.quantity,
                    f"{item.weight_kg:.2f}",
                ]
                for item in items
            ],
            widths_cm=[0.9, 1.6, 1.5, 1.5, 1.5, 2.2, 0.8, 1.0, 1.0, 0.9, 1.0, 0.9, 0.6, 0.7, 0.9],
            size=7.5,
        )
        document.para("尺寸单位 mm，重量单位 kg；钢重为 304 不锈钢部件重量。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _load(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "层板", "单层承载", "声明层载", "整柜承载", "声明整柜", "台面承载", "声明台面", "门高", "铰链", "圆角", "门缝", "抽屉缝", "人机高度"],
            [
                [
                    item.id,
                    item.shelf_count,
                    f"{item.shelf_capacity_kg:.0f} kg",
                    f"{item.shelf_load_kg:.1f} kg",
                    f"{item.cabinet_capacity_kg:.0f} kg",
                    f"{item.cabinet_load_kg:.1f} kg",
                    f"{item.worktop_capacity_kg_m2:.0f} kg/m²" if item.worktop is not None else "—",
                    f"{item.worktop_load_kg_m2:.1f} kg/m²" if item.worktop is not None else "—",
                    f"{item.door_height_mm:.0f}",
                    f"{item.hinge_count}（需 {item.required_hinges}/门）" if item.door_count else "—",
                    f"{item.corner_radius:g}",
                    f"{item.door_gap:g}" if item.door_count else "—",
                    f"{item.drawer_gap:g}" if item.drawer_count else "—",
                    _ergonomic(item),
                ]
                for item in items
            ],
            widths_cm=[0.9, 0.8, 1.3, 1.3, 1.3, 1.3, 1.4, 1.4, 0.9, 1.6, 0.8, 0.8, 1.0, 2.2],
            size=7.5,
        )
        for item in items:
            notes = [
                f"层板 {item.shelf_count} 层 × 单层 {item.shelf_capacity_kg:.0f} kg = 整柜 {item.cabinet_capacity_kg:.0f} kg",
                f"门缝 {item.door_gap:g} mm、抽屉缝 {item.drawer_gap:g} mm、可视缝隙 {item.visible_gap_mm:g} mm",
                f"圆角 R{item.corner_radius:g}（面板 {item.corner_panel.id} {item.corner_panel_thickness_mm:g} mm）",
            ]
            if item.utility_hole_count:
                notes.append(
                    f"水电孔 {item.utility_hole_count} 个，⌀{item.utility_hole_diameter:g} mm，"
                    f"边距 {item.utility_hole_edge_margin:g} mm，间距 {item.utility_hole_spacing:g} mm"
                )
            if item.sink_cutout_width:
                notes.append(
                    f"池体开孔 {item.sink_cutout_width:g}×{item.sink_cutout_depth:g} mm，"
                    f"到台面边 {item.sink_cutout_margin_mm:.0f} mm，占台面 {item.sink_cutout_ratio:.1%}，"
                    f"龙头孔 ⌀{item.faucet_hole_diameter:g} mm"
                )
            if item.vent_hole_count:
                notes.append(
                    f"通风百叶孔 {item.vent_hole_count} 个，⌀{item.vent_hole_diameter:g} mm，"
                    f"占门板 {item.vent_area_ratio:.2%}"
                )
            if item.foot_pedal or item.sealed:
                notes.append(f"脚踏 {'有' if item.foot_pedal else '无'}、门密封 {'有' if item.sealed else '无'}")
            document.para(f"{item.id}：" + "；".join(notes) + "。", size=8.5, color=(71, 85, 105))

    document.section("承载与人机校核", body)


def _ergonomic(item: Item) -> str:
    if item.structure == "station":
        return f"台面 {item.counter_height:.0f} / 工作台 {item.worktop_height:.0f}"
    if item.structure in ("bench", "sink_cabinet"):
        return f"台面 {item.worktop_height:.0f}"
    if item.structure == "seat_bench":
        return f"座高 {item.seat_height:.0f}"
    return f"高 {item.height:.0f} / 离地 {item.plinth_height:.0f}"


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
            f"工艺工时：开料 {hours['cut']:.2f} h、封边 {hours['edge_band']:.2f} h、CNC {hours['cnc']:.2f} h、"
            f"折弯 {hours['bend']:.2f} h、焊接 {hours['weld']:.2f} h、组装 {hours['assembly']:.2f} h。",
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
