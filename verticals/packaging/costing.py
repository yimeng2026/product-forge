"""包装/纸箱成本模型：纸板张数、印刷面积与色数、模切/压痕米数、粘箱工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.packaging@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


class PackagingCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        print_rate = float(pricing["print_per_m2_per_color"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in {item.material.id: item.material for item in items}.values():
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "flute": material.flute,
                    "grammage": material.grammage,
                    "thickness_mm": material.thickness,
                    "sheets": sheets,
                    "sheet_length_mm": material.sheet_length,
                    "sheet_width_mm": material.sheet_width,
                    "sheet_area_m2": _round(material.sheet_area_m2, 4),
                    "sheet_weight_kg": _round(material.sheet_weight_kg, 3),
                    "area_m2": _round(sheets * material.sheet_area_m2, 4),
                    "weight_kg": _round(sheets * material.sheet_weight_kg, 3),
                    "price_per_sheet": material.price_per_sheet,
                    "amount": _round(sheets * material.price_per_sheet),
                }
            )

        die_m = sum(item.die_length_mm * item.quantity for item in items) / 1000.0
        crease_m = sum(item.crease_length_mm * item.quantity for item in items) / 1000.0
        print_m2 = sum(item.print_area_m2 * item.quantity for item in items)
        color_m2 = sum(item.print_area_m2 * item.print_colors * item.quantity for item in items)
        boxes = sum(item.quantity for item in items if item.glue_length_mm > 0)

        die_hours = die_m / float(process["die_speed_m_per_min"]) / 60.0
        crease_hours = crease_m / float(process["crease_speed_m_per_min"]) / 60.0
        print_hours = print_m2 / float(process["print_speed_m2_per_min"]) / 60.0
        glue_hours = boxes * float(process["glue_minutes_per_box"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"纸板 {row['name']}",
                    "detail": f"{row['sheets']} 张 {row['sheet_length_mm']:g}×{row['sheet_width_mm']:g} mm",
                    "quantity": row["sheets"],
                    "unit": "张",
                    "unit_price": row["price_per_sheet"],
                    "amount": row["amount"],
                }
            )
        lines.append(
            {
                "id": "DIE",
                "label": "模切",
                "detail": f"刀线 {die_m:.2f} m，速度 {float(process['die_speed_m_per_min']):g} m/min",
                "quantity": _round(die_hours, 3),
                "unit": "h",
                "unit_price": labor,
                "amount": _round(die_hours * labor),
            }
        )
        if crease_m > 0:
            lines.append(
                {
                    "id": "CREASE",
                    "label": "压痕",
                    "detail": f"压痕线 {crease_m:.2f} m，速度 {float(process['crease_speed_m_per_min']):g} m/min",
                    "quantity": _round(crease_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": _round(crease_hours * labor),
                }
            )
        if print_m2 > 0:
            lines.append(
                {
                    "id": "PRINT",
                    "label": "印刷",
                    "detail": f"{print_m2:.2f} m²，{color_m2 / print_m2:.0f} 色平均",
                    "quantity": _round(print_m2, 3),
                    "unit": "m²",
                    "unit_price": _round(print_rate * (color_m2 / print_m2), 2),
                    "amount": _round(color_m2 * print_rate),
                }
            )
        if boxes:
            lines.append(
                {
                    "id": "GLUE",
                    "label": "粘箱",
                    "detail": f"{boxes} 只，每只 {float(process['glue_minutes_per_box']):g} min",
                    "quantity": _round(glue_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": _round(glue_hours * labor),
                }
            )
        lines.append(
            {
                "id": "SETUP",
                "label": "制版与调机",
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
                "category": item.label,
                "quantity": item.quantity,
                "material_id": item.material.id,
                "kind": item.material.kind,
                "flute": item.material.flute,
                "grammage": item.material.grammage,
                "thickness_mm": item.material.thickness,
                "blank_width_mm": _round(item.blank_width, 2),
                "blank_height_mm": _round(item.blank_height, 2),
                "blank_area_m2": _round(item.blank_area_m2, 6),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "die_length_m": _round(item.die_length_mm / 1000.0, 3),
                "crease_length_m": _round(item.crease_length_mm / 1000.0, 3),
                "crease_count": len(item.creases),
                "glue_tab_mm": _round(item.glue_tab, 1),
                "bleed_mm": _round(item.bleed, 1),
                "print_colors": item.print_colors,
                "print_area_m2": _round(item.print_area_m2, 5),
                "load_kg": _round(item.load_kg, 2),
                "load_capacity_kg": _round(item.load_capacity_kg(), 2),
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
                "die": _round(die_hours, 4),
                "crease": _round(crease_hours, 4),
                "print": _round(print_hours, 4),
                "glue": _round(glue_hours, 4),
                "total": _round(die_hours + crease_hours + print_hours + glue_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "print_per_m2_per_color": print_rate,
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
