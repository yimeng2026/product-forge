"""包装/纸箱成本模型：纸板张数、印刷面积与色数、模切/压痕米数、粘箱工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import money
from core.fab.nesting import sheet_counts

from .model import Item

QUOTE_CONTRACT = "quote.packaging@1.0.0"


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
                    "sheet_area_m2": money(material.sheet_area_m2, 4),
                    "sheet_weight_kg": money(material.sheet_weight_kg, 3),
                    "area_m2": money(sheets * material.sheet_area_m2, 4),
                    "weight_kg": money(sheets * material.sheet_weight_kg, 3),
                    "price_per_sheet": material.price_per_sheet,
                    "amount": money(sheets * material.price_per_sheet),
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
                "quantity": money(die_hours, 3),
                "unit": "h",
                "unit_price": labor,
                "amount": money(die_hours * labor),
            }
        )
        if crease_m > 0:
            lines.append(
                {
                    "id": "CREASE",
                    "label": "压痕",
                    "detail": f"压痕线 {crease_m:.2f} m，速度 {float(process['crease_speed_m_per_min']):g} m/min",
                    "quantity": money(crease_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": money(crease_hours * labor),
                }
            )
        if print_m2 > 0:
            lines.append(
                {
                    "id": "PRINT",
                    "label": "印刷",
                    "detail": f"{print_m2:.2f} m²，{color_m2 / print_m2:.0f} 色平均",
                    "quantity": money(print_m2, 3),
                    "unit": "m²",
                    "unit_price": money(print_rate * (color_m2 / print_m2), 2),
                    "amount": money(color_m2 * print_rate),
                }
            )
        if boxes:
            lines.append(
                {
                    "id": "GLUE",
                    "label": "粘箱",
                    "detail": f"{boxes} 只，每只 {float(process['glue_minutes_per_box']):g} min",
                    "quantity": money(glue_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": money(glue_hours * labor),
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
                "amount": money(len(items) * setup_price),
            }
        )

        direct = money(sum(line["amount"] for line in lines))
        overhead = money(direct * float(pricing["overhead_rate"]))
        margin = money((direct + overhead) * float(pricing["margin_rate"]))
        tax = money((direct + overhead + margin) * float(pricing["tax_rate"]))
        total = money(direct + overhead + margin + tax)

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
                "blank_width_mm": money(item.blank_width, 2),
                "blank_height_mm": money(item.blank_height, 2),
                "blank_area_m2": money(item.blank_area_m2, 6),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "die_length_m": money(item.die_length_mm / 1000.0, 3),
                "crease_length_m": money(item.crease_length_mm / 1000.0, 3),
                "crease_count": len(item.creases),
                "glue_tab_mm": money(item.glue_tab, 1),
                "bleed_mm": money(item.bleed, 1),
                "print_colors": item.print_colors,
                "print_area_m2": money(item.print_area_m2, 5),
                "load_kg": money(item.load_kg, 2),
                "load_capacity_kg": money(item.load_capacity_kg(), 2),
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
                "die": money(die_hours, 4),
                "crease": money(crease_hours, 4),
                "print": money(print_hours, 4),
                "glue": money(glue_hours, 4),
                "total": money(die_hours + crease_hours + print_hours + glue_hours, 4),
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
