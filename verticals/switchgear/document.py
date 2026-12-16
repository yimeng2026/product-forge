"""电气成套/配电柜 Word 交付文档。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.word import WordDocument, add_cost_section, add_dxf_list_section, add_nesting_section, add_quality_section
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
    _electrical(document, items)
    add_nesting_section(document, nesting)
    _cost(document, quote)
    add_quality_section(document, evidence)
    add_dxf_list_section(document, evidence)
    return Document(
        name="product.docx",
        role="document",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        content=document.save(),
    )


def _cover(document: WordDocument, ctx: RunContext, evidence: Mapping[str, Any], items: Sequence[Item]) -> None:
    document.para()
    document.para(str(ctx.design["project"]["name"]), size=26, bold=True, center=True)
    document.para("电气成套/配电柜交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"电气成套/配电柜（{len(items)} 种单件）"],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.thickness:g} mm {item.finish}" for item in items}))],
            ["防护等级", "、".join(sorted({item.ip_rating for item in items}))],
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
                ["激光割缝", f"{float(process['laser_kerf_mm']):g} mm"],
                ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["门缝", f"{float(process['door_gap_mm']):g} mm"],
                ["折弯半径", f"{float(process['bend_radius_mm']):g} mm"],
                ["切割速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["折弯速度", f"{float(process['bend_speed_m_per_min']):g} m/min"],
                ["焊接速度", f"{float(process['weld_speed_m_per_min']):g} m/min"],
                ["喷涂效率", f"{float(process['paint_m2_per_hour']):g} m²/h"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "牌号", "板厚", "表面", "板材", "单价", "板重"],
            [
                [
                    row["material_id"],
                    row["kind"],
                    f"{row['thickness_mm']:g} mm",
                    row["finish"],
                    f"{row['sheet_length_mm']:g}×{row['sheet_width_mm']:g}",
                    f"{row['price_per_m2']:,.2f} {quote['currency']}/m²",
                    f"{row['sheet_weight_kg']:,.2f} kg",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.2, 2.2, 2.2, 2.6, 3.2, 3.4, 2.6],
        )
        document.para(f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("柜体下料示意（橙线为折弯线，红框为门板开孔，绿圈为安装/接地孔）", size=10)
        document.picture(render_item_overview(items), f"{NOTE}：仅表示下料板件、折弯与开孔位置，不代表外观效果", width_cm=16.0)

    document.section("柜体与元件示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "结构", "牌号", "厚", "IP", "尺寸(mm)", "部件", "展开(m²)", "折弯(m)", "元件", "数量", "单重"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.structure,
                    item.material.kind,
                    f"{item.thickness:g}",
                    item.ip_rating,
                    f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                    len(item.parts),
                    f"{item.flat_area_m2:.3f}",
                    f"{item.bend_length_mm / 1000.0:.2f}",
                    item.component_count,
                    item.quantity,
                    f"{item.weight_kg:.2f}",
                ]
                for item in items
            ],
            widths_cm=[1.0, 2.0, 1.6, 1.4, 1.4, 0.7, 1.1, 2.6, 0.8, 1.2, 1.1, 0.9, 0.8, 1.0],
            size=7.5,
        )
        document.para("尺寸单位 mm，单重单位 kg。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _electrical(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "电压", "间隙", "爬电", "铜排", "电流", "密度", "温升", "发热", "风机", "支撑", "接地排"],
            [
                [
                    item.id,
                    f"{item.voltage:g} V",
                    f"{item.clearance_mm:g} mm",
                    f"{item.creepage_mm:g} mm",
                    f"{item.busbar.width:g}×{item.busbar.thickness:g}",
                    f"{item.busbar.current:g} A",
                    f"{item.busbar.current_density:.2f} A/mm²",
                    f"{item.busbar.temp_rise_k:.1f} K",
                    f"{item.heat_load_w:.0f} W",
                    item.fan_count,
                    item.support_count,
                    f"{item.pe_busbar_mm2:g} mm²",
                ]
                for item in items
            ],
            widths_cm=[1.2, 1.6, 1.4, 1.4, 1.8, 1.6, 2.2, 1.4, 1.4, 1.0, 1.0, 1.8],
            size=8,
        )
        for item in items:
            document.para(
                f"{item.id}：铜排 {item.busbar.length:g} mm × {item.busbar.phases} 相，损耗 {item.busbar.loss_w:.1f} W，"
                f"自然对流散热面积 {item.busbar.surface_m2:.3f} m²，柜体散热面积 {item.enclosure_surface_m2:.2f} m²。",
                size=8.5,
                color=(71, 85, 105),
            )

    document.section("电气与热设计校核", body)


def _cost(document: WordDocument, quote: Mapping[str, Any]) -> None:
    hours = quote["process_hours"]
    add_cost_section(
        document,
        quote,
        hours_note=f"工艺工时：切割 {hours['cut']:.2f} h、折弯 {hours['bend']:.2f} h、焊接 {hours['weld']:.2f} h、"
        f"喷涂 {hours['paint']:.2f} h、装配 {hours['assembly']:.2f} h、接线 {hours['wiring']:.2f} h。"
    )
