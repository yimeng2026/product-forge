"""光伏支架 Word 交付文档：封面、概览、结构示意、BOM、结构校核、排版、成本与证据。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.images import render_sheet_png
from core.fab.word import WordDocument
from core.pipeline import Document, RunContext

from .images import render_elevation, render_item_overview, render_load_diagram, render_section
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
    _checks(document, items)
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
    document.para("光伏支架交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"光伏支架（{len(items)} 种单件）"],
            ["品类", "、".join(sorted({str(CATEGORY_SPEC[item.category]["label"]) for item in items}))],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.material.thickness:g} mm {item.material.finish}" for item in items}))],
            ["地面粗糙度", str(ctx.design["site"]["exposure"])],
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
        site = ctx.design["site"]
        items: Sequence[Item] = ctx.require("items")[0]
        document.table(
            ["参数", "取值"],
            [
                ["基本风压", f"{float(site['basic_wind_pressure_kpa']):g} kPa"],
                ["高度系数", f"{float(site['height_coefficient']):g}"],
                ["计算风压 wk", f"{items[0].loads.wind_kpa:.3f} kPa"],
                ["基本雪压", f"{float(site['snow_load_kpa']):g} kPa"],
                ["雪载 sk", f"{items[0].loads.snow_load_kpa:.3f} kPa"],
                ["控制荷载", f"{items[0].loads.control_kpa:.3f} kPa"],
                ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["切割速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["冲孔节拍", f"{float(process['punch_holes_per_min']):g} 孔/min"],
                ["镀锌效率", f"{float(process['galvanize_m2_per_hour']):g} m²/h"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "牌号", "板厚", "表面", "标准板", "单价", "板重"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    row["finish"],
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    f"{row['price_per_kg']:,.2f} {quote['currency']}/kg",
                    f"{row['sheet_weight_kg']:,.2f} kg",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.2, 2.0, 2.0, 2.4, 3.4, 3.4, 2.6],
        )
        document.para(f"共 {sum(row['quantity'] for row in quote['items'])} 套，{len(quote['items'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        first = items[0]
        document.para("支架立面（蓝带为组件投影，红色为斜撑，灰色为基础）", size=10)
        document.picture(render_elevation(first), f"{NOTE}：{first.id} 立面布置", width_cm=16.0)
        document.para("支架剖面（倾角、组件排布与基础埋深）", size=10)
        document.picture(render_section(first), f"{NOTE}：{first.id} 剖面", width_cm=16.0)
        document.para("受力示意（横梁均布荷载、弯矩、立柱轴压与截面校核）", size=10)
        document.picture(render_load_diagram(first), f"{NOTE}：{first.id} 受力与截面", width_cm=16.0)
        if len(items) > 1:
            document.picture(render_item_overview(items), "各品类单件立面示意", width_cm=16.0)

    document.section("结构示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "牌号", "厚", "跨度", "高度", "板材", "型材", "镀锌(m²)", "螺栓", "基础(m³)", "数量", "单重"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.material.kind,
                    f"{item.material.thickness:g}",
                    f"{item.span:.0f}",
                    f"{item.height:.0f}",
                    f"{item.plate_weight_kg:.2f}",
                    f"{item.profile_weight_kg:.2f}",
                    f"{item.galvanized_area_m2:.2f}",
                    item.bolt_count,
                    f"{item.concrete_volume_m3:.3f}",
                    item.quantity,
                    f"{item.weight_kg:.2f}",
                ]
                for item in items
            ],
            widths_cm=[1.1, 1.9, 1.5, 1.2, 0.7, 1.1, 1.1, 1.1, 1.1, 1.5, 0.9, 1.3, 0.8, 1.0],
            size=7.5,
        )
        document.para("尺寸单位 mm，重量单位 kg；型材按截面面积 × 长度 × 密度，板材按面积 × 板厚 × 密度。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _checks(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "横梁", "q(kN/m)", "M(kN·m)", "σ(MPa)", "δ(mm)", "δ限", "立柱", "N(kN)", "N/(φA)", "镀锌", "基础"],
            [
                [
                    item.id,
                    item.sections.get("beam", "-") or "-",
                    f"{item.beam_line_load:.2f}",
                    f"{item.beam_moment:.2f}",
                    f"{item.beam_stress:.1f}",
                    f"{item.beam_deflection:.2f}",
                    f"L/{item.deflection_limit}",
                    item.sections.get("post", "-") or "-",
                    f"{item.post_axial:.2f}",
                    f"{item.post_stress:.1f}",
                    f"{item.zinc_um:g} μm",
                    f"{item.concrete_volume_m3:.3f} m³",
                ]
                for item in items
            ],
            widths_cm=[1.0, 1.9, 1.3, 1.4, 1.3, 1.3, 1.0, 1.9, 1.2, 1.4, 1.4, 1.5],
            size=7.5,
        )
        for item in items:
            document.para(
                f"{item.id}：控制荷载 {item.loads.control_kpa:.3f} kPa（风 {item.loads.wind_kpa:.3f}、雪 {item.loads.snow_load_kpa:.3f}），"
                f"横梁强度设计值 {item.material.strength_mpa:g} MPa，立柱轴压 {item.post_axial:.2f} kN，"
                f"抗倾覆力矩 {item.overturning_moment:.2f} kN·m，所需基础体积 {item.required_foundation_volume:.3f} m³。",
                size=8.5,
                color=(71, 85, 105),
            )

    document.section("结构校核", body)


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
            widths_cm=[3.0, 5.8, 2.0, 1.2, 2.4, 2.6],
            size=8.5,
        )
        hours = quote["process_hours"]
        document.para(
            f"工艺工时：切割 {hours['cut']:.2f} h、冲孔 {hours['punch']:.2f} h、折弯 {hours['bend']:.2f} h、"
            f"焊接 {hours['weld']:.2f} h、镀锌 {hours['galvanize']:.2f} h、组装 {hours['assembly']:.2f} h、"
            f"基础 {hours['foundation']:.2f} h。",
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
