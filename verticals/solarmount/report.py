"""光伏支架 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def solarmount_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    items: Sequence[Item] = ctx.data.get("items") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if items:
        site = ctx.design["site"]
        first = items[0]
        rows = [
            ["项目", escape(ctx.design["project"]["name"])],
            ["单件种类", len(items)],
            ["单件总数", sum(item.quantity for item in items)],
            ["品类", "、".join(sorted({str(CATEGORY_SPEC[item.category]["label"]) for item in items}))],
            ["材料", "、".join(sorted({f"{item.material.kind} {item.material.thickness:g} mm {item.material.finish}" for item in items}))],
            ["基本风压", f"{float(site['basic_wind_pressure_kpa']):g} kPa"],
            ["计算风压 wk", f"{first.loads.wind_kpa:.3f} kPa"],
            ["基本雪压", f"{float(site['snow_load_kpa']):g} kPa"],
            ["控制荷载", f"{first.loads.control_kpa:.3f} kPa"],
            ["地面粗糙度", escape(str(site["exposure"]))],
        ]
        sections.append(ReportSection("solarmount-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "solarmount-items",
                "支架单件",
                table(
                    ["编号", "名称", "品类", "牌号", "跨度", "高度", "倾角", "横梁", "立柱", "数量", "单重"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(str(CATEGORY_SPEC[item.category]["label"])),
                            escape(item.material.kind),
                            f"{item.span:.0f}",
                            f"{item.height:.0f}",
                            f"{item.tilt:g}°",
                            escape(item.sections.get("beam", "-") or "-"),
                            escape(item.sections.get("post", "-") or "-"),
                            item.quantity,
                            f"{item.weight_kg:.2f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "solarmount-checks",
                "结构校核",
                table(
                    ["编号", "q(kN/m)", "M(kN·m)", "σ(MPa)", "f(MPa)", "δ(mm)", "δ限(mm)", "N(kN)", "N/(φA)", "镀锌(μm)", "基础(m³)"],
                    [
                        [
                            escape(item.id),
                            f"{item.beam_line_load:.2f}",
                            f"{item.beam_moment:.2f}",
                            f"{item.beam_stress:.1f}",
                            f"{item.material.strength_mpa:.0f}",
                            f"{item.beam_deflection:.2f}",
                            f"{item.span / item.deflection_limit:.1f}",
                            f"{item.post_axial:.2f}",
                            f"{item.post_stress:.1f}",
                            f"{item.zinc_um:g}",
                            f"{item.concrete_volume_m3:.3f}",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        parts = [
            [
                escape(part.id),
                escape(item.name),
                escape(part.role),
                "钢板" if part.is_plate else "型材",
                escape(part.section or "-"),
                f"{part.length:.0f}",
                f"{part.width:.0f}",
                part.quantity,
                f"{part.weight_kg:.3f}",
            ]
            for item in items
            for part in item.parts
        ]
        sections.append(
            ReportSection(
                "solarmount-parts",
                "切割清单",
                table(["部件", "单件", "用途", "类型", "规格", "长度", "宽度", "数量", "单重"], parts),
            )
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("solarmount-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

    if quote:
        rows = [
            [escape(line["label"]), escape(line.get("detail", "")), f"{line['quantity']:g}", line["unit"], f"{line['amount']:,.2f}"]
            for line in quote["lines"]
        ]
        rows += [
            ["", "直接成本", "", "", f"{quote['direct_cost']:,.2f}"],
            ["", "管理费", "", "", f"{quote['overhead']:,.2f}"],
            ["", "毛利", "", "", f"{quote['margin']:,.2f}"],
            ["", "税", "", "", f"{quote['tax']:,.2f}"],
            ["", "合计", "", "", f"<strong>{quote['total']:,.2f} {escape(quote['currency'])}</strong>"],
        ]
        sections.append(ReportSection("solarmount-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
