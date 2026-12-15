"""铝型材/门窗 Word 交付文档：立面示意、节点示意、切割清单、抗风压与报价。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.images import render_sheet_png
from core.fab.word import WordDocument
from core.pipeline import Document, RunContext

from .images import render_item_overview, render_node
from .model import CATEGORY_SPEC, Item

NOTE = "示意图，非渲染效果图"


def build_product_document(ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
    items: Sequence[Item] = ctx.require("items")[0]
    nesting: Mapping[str, Any] = ctx.require("nesting")[0]
    quote: Mapping[str, Any] = ctx.require("quote")[0]

    document = WordDocument()
    _cover(document, ctx, evidence, items)
    _overview(document, ctx, quote)
    _elevation(document, items)
    _node(document, items)
    _bom(document, items)
    _cutlist(document, items)
    _performance(document, items)
    _hardware(document, items)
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
    document.para("铝型材/门窗交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"铝型材/门窗（{len(items)} 种单件）"],
            [
                "型材",
                "、".join(sorted({f"{item.profile.series} 系列 {item.profile.alloy} {item.profile.wall_thickness:g} mm" for item in items})),
            ],
            [
                "玻璃",
                "、".join(sorted({f"{item.glass.build}（{item.glass.glass_type}）" for item in items if item.glass is not None}))
                or "—",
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
        wind = ctx.design["wind"]
        document.table(
            ["工艺/环境参数", "取值"],
            [
                ["安装间隙", f"{float(process['install_gap_mm']):g} mm/边"],
                ["锯缝", f"{float(process['saw_kerf_mm']):g} mm"],
                ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["切割速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["铣孔工时", f"{float(process['drill_minutes_per_hole']):g} min/孔"],
                ["组角工时", f"{float(process['corner_crimp_minutes']):g} min/角码"],
                ["装配工时", f"{float(process['assembly_minutes_per_sash']):g} min/扇"],
                ["基本风压", f"{float(wind['basic_wind_pressure_kn_m2']):g} kN/m²"],
                ["计算高度", f"{float(wind['height_m']):g} m"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "种类", "规格", "板材(mm)", "张数", "单价"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    row["sheets"],
                    f"{row['price_per_m2']:,.2f} {quote['currency']}/m²",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.4, 1.8, 2.4, 3.4, 1.4, 3.6],
        )
        document.para(f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _elevation(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("立面示意：外框、中梃/横梃、固定玻璃与开启扇分割；橙线表示开启方向。", size=10)
        document.picture(
            render_item_overview(items),
            f"{NOTE}：仅表示立面分割与开启方式，不代表表面颜色与五金外观",
            width_cm=16.0,
        )

    document.section("立面示意", body)


def _node(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("节点示意：外框型材断面、玻璃与中空层、压条、密封胶条与排水孔位置。", size=10)
        document.picture(
            render_node(items[0]),
            f"{NOTE}：节点按 {items[0].profile.series} 系列型材与 {items[0].glass.build if items[0].glass else '无玻璃'} 绘制",
            width_cm=15.0,
        )

    document.section("节点示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "洞口(mm)", "系列", "壁厚", "玻璃", "扇数", "分格", "型材(m)", "型材(kg)", "玻璃(m²)", "数量"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    f"{item.width:.0f}×{item.height:.0f}",
                    item.profile.series,
                    f"{item.profile.wall_thickness:g}",
                    item.glass.build if item.glass else "—",
                    item.sash_count,
                    f"{item.columns}×{item.rows}",
                    f"{item.profile_length_m:.2f}",
                    f"{item.profile_weight_kg:.2f}",
                    f"{item.glass_area_m2:.3f}",
                    item.quantity,
                ]
                for item in items
            ],
            widths_cm=[1.0, 2.0, 1.5, 2.2, 0.8, 0.8, 1.9, 0.8, 0.9, 1.3, 1.3, 1.3, 0.8],
            size=7.5,
        )
        document.para("尺寸单位 mm，型材按米与重量，玻璃按面积。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _cutlist(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        rows = [
            [item.id, cut.purpose, f"{cut.length:.1f}", f"{cut.angle}°", cut.quantity, f"{cut.total_length_m:.3f}", f"{cut.weight_kg:.3f}"]
            for item in items
            for cut in item.profile_cuts
        ]
        document.table(
            ["编号", "用途", "长度(mm)", "角度", "数量", "总长(m)", "重量(kg)"],
            rows,
            widths_cm=[1.6, 4.6, 2.2, 1.4, 1.4, 2.2, 2.2],
            size=7.5,
        )
        for item in items:
            if item.panes:
                glass = "；".join(
                    f"{pane.id} {pane.role} {pane.width:.0f}×{pane.height:.0f}（{pane.area_m2:.3f} m²）" for pane in item.panes
                )
                document.para(f"{item.id} 玻璃：{glass}。", size=8, color=(71, 85, 105))
            if item.panels:
                panels = "；".join(f"{panel.id} {panel.length:.0f}×{panel.width:.0f}（{panel.area_m2:.3f} m²）" for panel in item.panels)
                document.para(f"{item.id} 窗台板：{panels}（90° 切割）。", size=8, color=(71, 85, 105))

    document.section("型材切割清单", body)


def _performance(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "wk(kN/m²)", "型材跨度", "挠度/限值", "玻璃跨度", "玻璃挠度", "最小玻璃厚", "水密", "气密", "立柱间距", "横梁间距", "结构胶"],
            [
                [
                    item.id,
                    f"{item.wind_pressure_kpa:.3f}",
                    f"{item.profile_span:.0f}",
                    f"{item.profile_deflection:.2f}/{item.deflection_limit:.2f}",
                    f"{item.glass_span:.0f}",
                    f"{item.glass_deflection:.2f}",
                    f"{item.required_glass_thickness:.1f}",
                    item.water_grade,
                    item.air_grade,
                    f"{item.mullion_spacing:.0f}" if item.mullion_spacing else "—",
                    f"{item.transom_spacing:.0f}" if item.transom_spacing else "—",
                    f"{item.structural_glue_width:.1f}" if item.structural_glue_width else "—",
                ]
                for item in items
            ],
            widths_cm=[1.0, 1.5, 1.2, 1.7, 1.2, 1.2, 1.4, 0.7, 0.7, 1.2, 1.2, 1.2],
            size=7.5,
        )
        document.para("挠度限值取跨度 L/175；型材惯性矩按系列规格表，玻璃按 1 m 宽板条计算。", size=8.5, color=(71, 85, 105))

    document.section("抗风压与物理性能", body)


def _hardware(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        rows = [
            [item.id, row.kind, row.name, row.quantity, row.unit, f"{row.quantity * row.unit_price:,.2f}"]
            for item in items
            for row in item.hardware
        ]
        if rows:
            document.table(["编号", "种类", "名称", "数量", "单位", "金额"], rows, widths_cm=[1.6, 2.2, 2.6, 1.4, 1.2, 2.4], size=8)
        else:
            document.para("本单件无五金。", size=9)
        document.table(
            ["编号", "组角角码", "45° 框数", "排水单元", "每扇孔数", "孔径(mm)", "最大间距(mm)", "实测排水孔"],
            [
                [
                    item.id,
                    item.corner_cleats,
                    item.mitered_frames,
                    item.drain_units,
                    item.drain_holes_per_unit,
                    f"{item.drain_hole_diameter:g}",
                    f"{item.drain_spacing:.0f}" if item.drain_spacing else "—",
                    item.drain_hole_count,
                ]
                for item in items
            ],
            widths_cm=[1.6, 1.8, 1.6, 1.6, 1.6, 1.6, 2.2, 2.0],
            size=8,
        )

    document.section("五金与排水", body)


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
            f"工艺工时：切割 {hours['cut']:.2f} h、铣孔 {hours['drill']:.2f} h、组角 {hours['crimp']:.2f} h、"
            f"装配 {hours['assembly']:.2f} h、五金安装 {hours['hardware']:.2f} h。",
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
