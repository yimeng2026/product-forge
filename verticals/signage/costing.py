"""标识/亚克力成本模型：材料面积、切割/雕刻工时、UV 面积、LED 数量、折弯与粘接工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.signage@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


class SignageCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        uv_price = float(pricing["uv_per_m2"])
        led_price = float(pricing["led_price"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in {item.material.id: item.material for item in items}.values():
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            area = sheets * material.sheet_area_m2
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "thickness_mm": material.thickness,
                    "sheets": sheets,
                    "sheet_length_mm": _round(material.sheet_length, 1),
                    "sheet_width_mm": _round(material.sheet_width, 1),
                    "sheet_area_m2": _round(material.sheet_area_m2, 4),
                    "sheet_weight_kg": _round(material.sheet_weight_kg, 3),
                    "area_m2": _round(area, 4),
                    "weight_kg": _round(area * (material.thickness / 1000.0) * material.density, 3),
                    "price_per_m2": material.price_per_m2,
                    "amount": _round(area * material.price_per_m2),
                }
            )

        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        engrave_m = sum(item.engrave_length * item.quantity for item in items) / 1000.0
        uv_m2 = sum(item.uv_area_m2 * item.quantity for item in items)
        bend_lines = sum(item.bend_line_count * item.quantity for item in items)
        led_total = sum((item.led.count if item.led else 0) * item.quantity for item in items)
        glue_m = sum(item.glue_length_mm * item.quantity for item in items) / 1000.0

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        engrave_hours = engrave_m / float(process["engrave_speed_m_per_min"]) / 60.0
        bend_hours = bend_lines * float(process["bend_minutes_per_line"]) / 60.0
        led_hours = led_total * float(process["led_minutes_per_unit"]) / 60.0
        glue_hours = glue_m * float(process["glue_minutes_per_m"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"材料 {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        lines.append(
            {
                "id": "CUT",
                "label": "激光切割",
                "detail": f"轮廓 {cut_m:.2f} m，速度 {float(process['cut_speed_m_per_min']):g} m/min",
                "quantity": _round(cut_hours, 3),
                "unit": "h",
                "unit_price": labor,
                "amount": _round(cut_hours * labor),
            }
        )
        if engrave_m > 0:
            lines.append(
                {
                    "id": "ENGRAVE",
                    "label": "雕刻",
                    "detail": f"路径 {engrave_m:.2f} m，速度 {float(process['engrave_speed_m_per_min']):g} m/min",
                    "quantity": _round(engrave_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": _round(engrave_hours * labor),
                }
            )
        if uv_m2 > 0:
            lines.append(
                {
                    "id": "UV",
                    "label": "UV 打印",
                    "detail": f"{uv_m2:.2f} m²",
                    "quantity": _round(uv_m2, 3),
                    "unit": "m²",
                    "unit_price": uv_price,
                    "amount": _round(uv_m2 * uv_price),
                }
            )
        if bend_lines:
            lines.append(
                {
                    "id": "BEND",
                    "label": "折弯",
                    "detail": f"{bend_lines} 条折弯线，每条 {float(process['bend_minutes_per_line']):g} min",
                    "quantity": _round(bend_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": _round(bend_hours * labor),
                }
            )
        if led_total:
            lines.append(
                {
                    "id": "LED",
                    "label": "LED 安装",
                    "detail": f"{led_total} 颗，每颗 {float(process['led_minutes_per_unit']):g} min",
                    "quantity": led_total,
                    "unit": "颗",
                    "unit_price": led_price,
                    "amount": _round(led_total * led_price),
                }
            )
        if glue_m > 0:
            lines.append(
                {
                    "id": "GLUE",
                    "label": "粘接",
                    "detail": f"胶缝 {glue_m:.2f} m，{float(process['glue_minutes_per_m']):g} min/m",
                    "quantity": _round(glue_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": _round(glue_hours * labor),
                }
            )
        lines.append(
            {
                "id": "SETUP",
                "label": "排版与装夹",
                "detail": f"{len(items)} 种单件",
                "quantity": len(items),
                "unit": "次",
                "unit_price": setup_price,
                "amount": _round(len(items) * setup_price),
            }
        )

        direct = _round(sum(line["amount"] for line in lines))
        overhead = _round(direct * float(pricing["overhead_rate"]))
        margin = _round((direct + overhead) * float(pricing["margin_rate"]))
        tax = _round((direct + overhead + margin) * float(pricing["tax_rate"]))
        total = _round(direct + overhead + margin + tax)

        item_rows = [
            {
                "item_id": item.id,
                "name": item.name,
                "quantity": item.quantity,
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": item.material.thickness,
                "flat_width_mm": _round(item.flat_width, 2),
                "flat_height_mm": _round(item.flat_height, 2),
                "flat_area_m2": _round(item.flat_area_m2, 5),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "text_height_mm": item.text_height,
                "stroke_width_mm": item.stroke_width,
                "engrave_depth_mm": item.engrave_depth,
                "engrave_length_m": _round(item.engrave_length / 1000.0, 3),
                "uv_area_m2": _round(item.uv_area_m2, 4),
                "led_count": item.led.count if item.led else 0,
                "bend_lines": item.bend_line_count,
                "cut_length_m": _round(item.cut_length_mm / 1000.0, 3),
                "glue_length_m": _round(item.glue_length_mm / 1000.0, 3),
            }
            for item in items
        ]

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "items": item_rows,
            "lines": lines,
            "process_hours": {
                "cut": _round(cut_hours, 4),
                "engrave": _round(engrave_hours, 4),
                "bend": _round(bend_hours, 4),
                "led": _round(led_hours, 4),
                "glue": _round(glue_hours, 4),
                "total": _round(cut_hours + engrave_hours + bend_hours + led_hours + glue_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "uv_per_m2": uv_price,
                "led_price": led_price,
                "setup_per_item": setup_price,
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
        lines.append(f"| {line['label']} | {line['quantity']:g} | {line['unit']} | {line['unit_price']:,.2f} | {line['amount']:,.2f} |")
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
