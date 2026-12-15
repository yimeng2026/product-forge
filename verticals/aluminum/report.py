"""铝型材/门窗 HTML 报告的附加章节。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.pipeline import RunContext
from core.reporting import ReportSection, escape, table

from .model import CATEGORY_SPEC, Item


def aluminum_report_sections(ctx: RunContext) -> Sequence[ReportSection]:
    items: Sequence[Item] = ctx.data.get("items") or []
    nesting: Mapping[str, Any] = ctx.data.get("nesting") or {}
    quote: Mapping[str, Any] = ctx.data.get("quote") or {}
    sections: list[ReportSection] = []

    if items:
        process = ctx.design["process"]
        wind = ctx.design["wind"]
        rows = [
            ["项目", escape(ctx.design["project"]["name"])],
            ["单件种类", len(items)],
            ["单件总数", sum(item.quantity for item in items)],
            ["型材总长(m)", f"{sum(item.profile_length_m * item.quantity for item in items):.2f}"],
            ["型材总重(kg)", f"{sum(item.profile_weight_kg * item.quantity for item in items):.2f}"],
            ["玻璃面积(m²)", f"{sum(item.glass_area_m2 * item.quantity for item in items):.3f}"],
            ["安装间隙(mm)", f"{float(process['install_gap_mm']):g}"],
            ["锯缝(mm)", f"{float(process['saw_kerf_mm']):g}"],
            ["排版间距(mm)", f"{float(process['sheet_spacing_mm']):g}"],
            ["基本风压(kN/m²)", f"{float(wind['basic_wind_pressure_kn_m2']):g}"],
            ["计算高度(m)", f"{float(wind['height_m']):g}"],
        ]
        sections.append(ReportSection("aluminum-overview", "产品概览", table(["项目", "内容"], rows)))
        sections.append(
            ReportSection(
                "aluminum-items",
                "单件清单",
                table(
                    ["编号", "名称", "品类", "洞口(mm)", "系列", "壁厚", "玻璃", "扇数", "分格", "数量"],
                    [
                        [
                            escape(item.id),
                            escape(item.name),
                            escape(CATEGORY_SPEC[item.category]["label"]),
                            f"{item.width:.0f}×{item.height:.0f}",
                            escape(item.profile.series),
                            f"{item.profile.wall_thickness:g}",
                            escape(item.glass.build if item.glass else "—"),
                            item.sash_count,
                            f"{item.columns}×{item.rows}",
                            item.quantity,
                        ]
                        for item in items
                    ],
                ),
            )
        )
        sections.append(
            ReportSection(
                "aluminum-performance",
                "抗风压与物理性能",
                table(
                    ["编号", "wk(kN/m²)", "型材挠度(mm)", "限值(mm)", "玻璃挠度(mm)", "最小玻璃厚(mm)", "水密", "气密", "结构胶(mm)"],
                    [
                        [
                            escape(item.id),
                            f"{item.wind_pressure_kpa:.3f}",
                            f"{item.profile_deflection:.2f}",
                            f"{item.deflection_limit:.2f}",
                            f"{item.glass_deflection:.2f}",
                            f"{item.required_glass_thickness:.1f}",
                            item.water_grade,
                            item.air_grade,
                            f"{item.structural_glue_width:.1f}" if item.structural_glue_width else "—",
                        ]
                        for item in items
                    ],
                ),
            )
        )
        cut_rows = [
            [
                escape(item.id),
                escape(cut.purpose),
                f"{cut.length:.1f}",
                f"{cut.angle}°",
                cut.quantity,
                f"{cut.total_length_m:.3f}",
                f"{cut.weight_kg:.3f}",
            ]
            for item in items
            for cut in item.profile_cuts
        ]
        sections.append(
            ReportSection(
                "aluminum-cutlist",
                "型材切割清单",
                table(["编号", "用途", "长度(mm)", "角度", "数量", "总长(m)", "重量(kg)"], cut_rows),
            )
        )
        glass_rows = [
            [
                escape(item.id),
                escape(pane.id),
                escape(pane.role),
                escape(pane.build),
                escape(pane.glass_type),
                f"{pane.width:.0f}×{pane.height:.0f}",
                f"{pane.area_m2:.3f}",
            ]
            for item in items
            for pane in item.panes
        ]
        sections.append(
            ReportSection(
                "aluminum-glass",
                "玻璃与窗台板",
                table(["编号", "件号", "用途", "规格", "类型", "尺寸(mm)", "面积(m²)"], glass_rows),
            )
        )
        hardware_rows = [
            [escape(item.id), escape(row.kind), escape(row.name), row.quantity, escape(row.unit)]
            for item in items
            for row in item.hardware
        ]
        sections.append(
            ReportSection(
                "aluminum-hardware",
                "五金与排水",
                table(["编号", "种类", "名称", "数量", "单位"], hardware_rows)
                + table(
                    ["编号", "组角角码", "45° 框数", "排水单元", "每扇孔数", "孔径(mm)", "最大间距(mm)"],
                    [
                        [
                            escape(item.id),
                            item.corner_cleats,
                            item.mitered_frames,
                            item.drain_units,
                            item.drain_holes_per_unit,
                            f"{item.drain_hole_diameter:g}",
                            f"{item.drain_spacing:.0f}" if item.drain_spacing else "—",
                        ]
                        for item in items
                    ],
                ),
            )
        )

    if nesting.get("sheets"):
        rows = [
            [escape(sheet["sheet_id"]), escape(sheet["material_name"]), f"{sheet['length_mm']:g}×{sheet['width_mm']:g}", len(sheet["placements"])]
            for sheet in nesting["sheets"]
        ]
        sections.append(ReportSection("aluminum-nesting", "排版", table(["板", "材料", "尺寸(mm)", "件数"], rows)))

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
        sections.append(ReportSection("aluminum-quote", "报价", table(["项目", "说明", "数量", "单位", "金额"], rows, cls="quote")))

    return sections
