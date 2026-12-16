"""木门/定制门 Word 交付文档。"""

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
    document.para("木门/定制门交付文档", size=15, center=True)
    document.para(NOTE, size=9, center=True, color=(107, 114, 128))
    document.para()
    document.table(
        ["项目", "内容"],
        [
            ["垂直", f"木门/定制门（{len(items)} 种单件）"],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.thickness:g} mm" for item in items}))],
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
                ["排版间距", f"{float(process['spacing_mm']):g} mm"],
                ["边料", f"{float(process['trim_mm']):g} mm"],
                ["门缝", f"{float(process['door_gap_mm']):g} mm"],
                ["封边修边余量", f"{float(process['edge_trim_mm']):g} mm"],
                ["开料速度", f"{float(process['cut_speed_m_per_min']):g} m/min"],
                ["CNC 速度", f"{float(process['cnc_speed_m_per_min']):g} m/min"],
                ["封边速度", f"{float(process['edge_band_m_per_min']):g} m/min"],
                ["油漆效率", f"{float(process['paint_m2_per_hour']):g} m²/h"],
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
                    f"{row['sheet_weight_kg']:,.2f} kg",
                ]
                for row in quote["materials"]
            ],
            widths_cm=[3.4, 2.4, 2.4, 3.4, 3.6, 2.6],
        )
        document.para(f"共 {sum(row['quantity'] for row in quote['items'])} 件，{len(quote['items'])} 种单件。", size=9, color=(71, 85, 105))

    document.section("产品概览", body)


def _schematic(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.para("单件下料示意（蓝线为封边边，绿圈为五金孔，橙框为百叶槽，蓝框为玻璃洞）", size=10)
        document.picture(render_item_overview(items), f"{NOTE}：仅表示下料部件与工艺位置，不代表外观效果", width_cm=16.0)

    document.section("下料与工艺示意", body)


def _bom(document: WordDocument, items: Sequence[Item]) -> None:
    def body() -> None:
        document.table(
            ["编号", "名称", "品类", "材料", "厚", "洞口(mm)", "部件", "展开(m²)", "封边(m)", "五金", "玻璃", "芯材", "百叶", "数量", "单重"],
            [
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    item.material.kind,
                    f"{item.thickness:g}",
                    f"{item.width:.0f}×{item.height:.0f}",
                    len(item.parts),
                    f"{item.flat_area_m2:.3f}",
                    f"{item.edge_length_mm / 1000.0:.2f}",
                    item.hardware_sets,
                    f"{item.glass.thickness:g}" if item.glass else "—",
                    item.core.kind if item.core else "—",
                    item.louver.slat_count if item.louver else "—",
                    item.quantity,
                    f"{item.weight_kg:.2f}",
                ]
                for item in items
            ],
            widths_cm=[1.0, 2.2, 1.6, 1.5, 0.7, 2.1, 0.8, 1.2, 1.2, 0.8, 0.8, 1.0, 0.8, 0.8, 1.0],
            size=7.5,
        )
        document.para("尺寸单位 mm，单重单位 kg。", size=8.5, color=(107, 114, 128))

    document.section("单件清单（BOM）", body)


def _cost(document: WordDocument, quote: Mapping[str, Any]) -> None:
    hours = quote["process_hours"]
    add_cost_section(
        document,
        quote,
        hours_note=f"工艺工时：开料 {hours['cut']:.2f} h、CNC {hours['cnc']:.2f} h、钻孔 {hours['drill']:.2f} h、"
        f"封边 {hours['edge']:.2f} h、油漆 {hours['paint']:.2f} h、组装 {hours['assembly']:.2f} h。"
    )
