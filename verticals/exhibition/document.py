"""展陈/展台 Word 交付文档。"""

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
    _physics(document, items)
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
    document.para("展陈/展台交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"展陈/展台（{len(items)} 种单件）"],
            ["品类", "、".join(sorted({CATEGORY_SPEC[item.category]["label"] for item in items}))],
            ["连接方式", "、".join(sorted({item.connection for item in items}))],
            ["型材系列", "、".join(sorted({item.frame_series for item in items}))],
            ["规则包", f"{ctx.rule_pack.id} {ctx.rule_pack.version}（启用 {ctx.rule_pack.enabled_count} 条）"],
            ["运行", ctx.run_id],
            ["判定", evidence.get("verdict", "")],
            ["生成时间", ctx.created_at],
        ],
        widths_cm=[4.0, 12.0],
    )


def _overview(document: WordDocument, ctx: RunContext, quote: Mapping[str, Any]) -> None:
    def body() -> None:
        venue = ctx.design["venue"]
        process = ctx.design["process"]
        document.table(
            ["场地与工艺参数", "取值"],
            [
                ["通道宽度", f"{float(venue['aisle_width_mm']):g} mm"],
                ["标准展位柱网", f"{float(venue['booth_grid_mm']):g} mm"],
                ["场馆净高", f"{float(venue['ceiling_height_mm']):g} mm"],
                ["排版间距", f"{float(process['sheet_spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["开料速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["CNC 单孔", f"{float(process['cnc_minutes_per_hole']):g} min"],
                ["组装效率", f"{float(process['assembly_minutes_per_m2']):g} min/m²"],
                ["喷绘效率", f"{float(process['print_m2_per_hour']):g} m²/h"],
                ["灯光安装", f"{float(process['light_minutes_per_led']):g} min/颗"],
            ],
            widths_cm=[6.0, 10.0],
        )
        document.para()
        document.table(
            ["材料编号", "名称", "种类", "单位", "防火等级", "单价", "用量", "整板"],
            [
                [
                    row["material_id"],
                    row["name"],
                    row["kind"],
                    row["unit"],
                    row["fire_rating"],
                    f"{row['price_per_unit']:,.2f} {quote['currency']}",
                    f"{row['quantity']:,.4f}",
                    f"{row['sheets']} 张" if "sheets" in row else "—",
                ]
                for row in ctx.design["materials"]
            ],
            widths_cm=[3.4, 4.0, 2.0, 1.0, 1.8, 2.4, 2.0, 1.4],
        )
        document.para(f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("面材模块展开示意（绿圈为连接孔、散热孔与地台螺栓孔）", size=10)
        document.picture(render_item_overview(items), f"{NOTE}：仅表示模块划分与开孔位置，不代表外观效果", width_cm=16.0)

    document.section("展位与结构示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "结构", "尺寸(mm)", "系列", "连接", "复用", "模块", "板材(m²)", "亚克力(m²)", "型材(m)", "画面(m²)", "LED", "数量"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.structure,
                    f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f}",
                    item.frame_series,
                    item.connection,
                    item.reuse_cycles,
                    item.module_count,
                    f"{item.wood_area_m2:.3f}",
                    f"{item.acrylic_area_m2:.3f}",
                    f"{item.aluminum_length_m:.2f}",
                    f"{item.print_area_m2:.3f}",
                    item.led_count,
                    item.quantity,
                ]
                for item in items
            ],
            widths_cm=[0.9, 1.8, 1.4, 1.1, 2.4, 0.7, 1.2, 0.7, 0.7, 1.0, 1.1, 1.0, 0.9, 0.6, 0.6],
            size=7,
        )
        document.para("尺寸单位 mm。板材与亚克力按展开面积、型材按米、画面按平方米、LED 按颗。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _physics(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "型材(m)", "角件", "连接件", "单件荷载(kg)", "自重(kg)", "配重(kg)", "总重(kg)", "高宽比", "功率(W)", "温升(K)", "挠度(mm)"],
            [
                [
                    item.id,
                    f"{item.frame_length_m:.2f}",
                    item.corner_count,
                    item.connector_count,
                    f"{item.connector_load_kg:.2f}",
                    f"{item.self_weight_kg:.2f}",
                    f"{item.ballast_kg:.2f}",
                    f"{item.total_weight_kg:.2f}",
                    f"{item.aspect_ratio:.2f}",
                    f"{item.power_w:.1f}",
                    f"{item.temp_rise_k:.1f}",
                    f"{item.deflection_mm:.2f}",
                ]
                for item in items
            ],
            widths_cm=[1.2, 1.4, 1.0, 1.2, 1.9, 1.5, 1.5, 1.5, 1.2, 1.4, 1.2, 1.4],
            size=8,
        )
        for item in items:
            document.para(
                f"{item.id}：模块最大 {item.module_max_used_mm:.0f} mm（上限 {item.module_max_mm:.0f} mm），"
                f"喷绘占比 {item.print_ratio:.1%}，散热孔 {item.vent_area_cm2:.2f} cm²"
                f"（需求 {item.vent_required_cm2:.2f} cm²）。",
                size=8.5,
                color=(71, 85, 105),
            )

    document.section("结构与物理校核", body)


def _cost(document: WordDocument, quote: Mapping[str, Any]) -> None:
    hours = quote["process_hours"]
    add_cost_section(
        document,
        quote,
        hours_note=f"工艺工时：开料 {hours['cut']:.2f} h、CNC 开孔 {hours['cnc']:.2f} h、组装 {hours['assembly']:.2f} h、"
        f"喷绘 {hours['print']:.2f} h、灯光 {hours['light']:.2f} h，合计 {hours['total']:.2f} h。"
    )
