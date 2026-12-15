"""钣金成本模型：材料（按板材张数计重）+ 工艺工时 + 表面处理 + 管理费/毛利/税。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Part
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.sheetmetal@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


class SheetMetalCostModel:
    def cost(
        self,
        design: Mapping[str, Any],
        parts: Sequence[Part],
        nesting: Mapping[str, Any],
    ) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor_rate = float(pricing["labor_rate_per_hour"])
        powder_price = float(pricing["powder_per_m2"])
        setup_price = float(pricing["setup_per_part"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in {part.material.id: part.material for part in parts}.values():
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            weight = sheets * material.sheet_weight_kg
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "grade": material.grade,
                    "thickness_mm": material.thickness,
                    "sheets": sheets,
                    "sheet_area_m2": _round(material.sheet_area_m2, 4),
                    "weight_kg": _round(weight, 3),
                    "price_per_kg": material.price_per_kg,
                    "amount": _round(weight * material.price_per_kg),
                }
            )

        cut_m = sum(part.cut_length_mm * part.quantity for part in parts) / 1000.0
        bend_lines = sum(part.bend_line_count * part.quantity for part in parts)
        weld_m = sum(part.weld_length_mm * part.quantity for part in parts) / 1000.0
        powder_area = sum(part.flat_area_m2 * part.quantity for part in parts if part.finish == "powder") * 2

        laser_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        bend_hours = bend_lines * float(process["bend_minutes_per_line"]) / 60.0
        weld_hours = weld_m / float(process["weld_speed_m_per_min"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"材料 {row['name']}",
                    "detail": f"{row['grade']} {row['thickness_mm']:g} mm，{row['sheets']} 张板",
                    "quantity": row["weight_kg"],
                    "unit": "kg",
                    "unit_price": row["price_per_kg"],
                    "amount": row["amount"],
                }
            )
        lines.append(
            {
                "id": "LASER",
                "label": "激光切割",
                "detail": f"切割长度 {cut_m:.2f} m，速度 {float(process['cut_speed_m_per_min']):g} m/min",
                "quantity": _round(laser_hours, 3),
                "unit": "h",
                "unit_price": labor_rate,
                "amount": _round(laser_hours * labor_rate),
            }
        )
        lines.append(
            {
                "id": "BEND",
                "label": "折弯",
                "detail": f"{bend_lines} 条折弯线，每条 {float(process['bend_minutes_per_line']):g} min",
                "quantity": _round(bend_hours, 3),
                "unit": "h",
                "unit_price": labor_rate,
                "amount": _round(bend_hours * labor_rate),
            }
        )
        lines.append(
            {
                "id": "WELD",
                "label": "焊接",
                "detail": f"焊缝 {weld_m:.2f} m，速度 {float(process['weld_speed_m_per_min']):g} m/min",
                "quantity": _round(weld_hours, 3),
                "unit": "h",
                "unit_price": labor_rate,
                "amount": _round(weld_hours * labor_rate),
            }
        )
        if powder_area > 0:
            lines.append(
                {
                    "id": "POWDER",
                    "label": "喷粉",
                    "detail": f"双面 {powder_area:.2f} m²",
                    "quantity": _round(powder_area, 3),
                    "unit": "m²",
                    "unit_price": powder_price,
                    "amount": _round(powder_area * powder_price),
                }
            )
        lines.append(
            {
                "id": "SETUP",
                "label": "装夹与编程",
                "detail": f"{len(parts)} 种零件",
                "quantity": len(parts),
                "unit": "次",
                "unit_price": setup_price,
                "amount": _round(len(parts) * setup_price),
            }
        )

        direct = _round(sum(line["amount"] for line in lines))
        overhead = _round(direct * float(pricing["overhead_rate"]))
        margin = _round((direct + overhead) * float(pricing["margin_rate"]))
        tax = _round((direct + overhead + margin) * float(pricing["tax_rate"]))
        total = _round(direct + overhead + margin + tax)

        part_rows = [
            {
                "part_id": part.id,
                "name": part.name,
                "quantity": part.quantity,
                "material_id": part.material.id,
                "grade": part.material.grade,
                "thickness_mm": part.thickness,
                "flat_width_mm": _round(part.flat_width, 2),
                "flat_height_mm": _round(part.flat_height, 2),
                "flat_area_m2": _round(part.flat_area_m2, 5),
                "weight_kg": _round(part.weight_kg, 4),
                "total_weight_kg": _round(part.weight_kg * part.quantity, 4),
                "bend_lines": part.bend_line_count,
                "cut_length_m": _round(part.cut_length_mm / 1000.0, 3),
                "weld_length_m": _round(part.weld_length_mm / 1000.0, 3),
                "finish": part.finish,
            }
            for part in parts
        ]

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "parts": part_rows,
            "lines": lines,
            "process_hours": {
                "laser": _round(laser_hours, 4),
                "bend": _round(bend_hours, 4),
                "weld": _round(weld_hours, 4),
                "total": _round(laser_hours + bend_hours + weld_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor_rate,
                "powder_per_m2": powder_price,
                "setup_per_part": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }


def render_quote_md(quote: Mapping[str, Any]) -> str:
    lines = [
        f"# 报价单：{quote['project']}",
        "",
        f"币种：{quote['currency']}　合计：**{quote['total']:,.2f}**",
        "",
        "| 项目 | 数量 | 单位 | 单价 | 金额 |",
        "| --- | ---: | --- | ---: | ---: |",
    ]
    for line in quote["lines"]:
        lines.append(
            f"| {line['label']} | {line['quantity']:g} | {line['unit']} | {line['unit_price']:,.2f} | {line['amount']:,.2f} |"
        )
    lines += [
        "",
        f"- 直接成本：{quote['direct_cost']:,.2f}",
        f"- 管理费：{quote['overhead']:,.2f}",
        f"- 毛利：{quote['margin']:,.2f}",
        f"- 税：{quote['tax']:,.2f}",
        f"- 合计：{quote['total']:,.2f}",
        "",
    ]
    return "\n".join(lines)
