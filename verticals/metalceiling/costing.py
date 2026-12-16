"""金属吊顶/墙面成本模型：面积、折边米数、孔数、涂层面积、龙骨/配件与工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money
from core.fab.nesting import sheet_counts

from .model import Item

QUOTE_CONTRACT = "quote.metalceiling@1.0.0"


class MetalCeilingCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        coating_price = float(pricing["coating_per_m2"])
        keel_price = float(pricing["keel_per_m"])
        hanger_price = float(pricing["hanger_price"])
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
                    "sheet_length_mm": money(material.sheet_length, 1),
                    "sheet_width_mm": money(material.sheet_width, 1),
                    "sheet_area_m2": money(material.sheet_area_m2, 4),
                    "sheet_weight_kg": money(material.sheet_weight_kg, 3),
                    "area_m2": money(area, 4),
                    "weight_kg": money(area * (material.thickness / 1000.0) * material.density, 3),
                    "price_per_m2": material.price_per_m2,
                    "amount": money(area * material.price_per_m2),
                }
            )

        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        bend_m = sum(item.bend_length_mm * item.quantity for item in items) / 1000.0
        holes = sum(len(item.holes) * item.quantity for item in items)
        weld_m = sum(item.weld_length_mm * item.quantity for item in items) / 1000.0
        coat_m2 = sum(item.coating_area_m2 * item.quantity for item in items)
        keel_m = sum(item.keel_length_m * item.quantity for item in items)
        hangers = sum(item.hanger_count * item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        bend_hours = bend_m / float(process["bend_m_per_min"]) / 60.0
        punch_hours = holes / float(process["punch_holes_per_min"]) / 60.0
        weld_hours = weld_m / float(process["weld_m_per_min"]) / 60.0
        coat_hours = coat_m2 / float(process["coat_m2_per_hour"])

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"板材 {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        lines.append(labor_line("CUT", "激光切割", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if bend_m > 0:
            lines.append(labor_line("BEND", "折弯", f"折边 {bend_m:.2f} m", bend_hours, labor))
        if holes:
            lines.append(
                {
                    "id": "PUNCH",
                    "label": "冲孔",
                    "detail": f"{holes} 个孔",
                    "quantity": money(punch_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": money(punch_hours * labor),
                }
            )
        if weld_m > 0:
            lines.append(labor_line("WELD", "焊接", f"角缝 {weld_m:.2f} m", weld_hours, labor))
        if coat_m2 > 0:
            lines.append(
                {
                    "id": "COAT",
                    "label": "涂层",
                    "detail": f"{coat_m2:.2f} m²，{'PVDF' if items[0].coating == 'pvdf' else '粉末'}",
                    "quantity": money(coat_m2, 3),
                    "unit": "m²",
                    "unit_price": coating_price,
                    "amount": money(coat_m2 * coating_price),
                }
            )
            lines.append(labor_line("COAT-LABOR", "喷涂工时", f"{coat_m2:.2f} m²，{float(process['coat_m2_per_hour']):g} m²/h", coat_hours, labor))
        lines.append(
            {
                "id": "KEEL",
                "label": "龙骨",
                "detail": f"{keel_m:.2f} m",
                "quantity": money(keel_m, 3),
                "unit": "m",
                "unit_price": keel_price,
                "amount": money(keel_m * keel_price),
            }
        )
        lines.append(
            {
                "id": "HANGER",
                "label": "吊件/挂件",
                "detail": f"{hangers} 个",
                "quantity": hangers,
                "unit": "个",
                "unit_price": hanger_price,
                "amount": money(hangers * hanger_price),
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
                "quantity": item.quantity,
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": item.material.thickness,
                "width_mm": money(item.width, 2),
                "height_mm": money(item.height, 2),
                "flat_width_mm": money(item.flat_width, 2),
                "flat_height_mm": money(item.flat_height, 2),
                "flat_area_m2": money(item.flat_area_m2, 5),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "bend_count": len(item.bends),
                "bend_length_m": money(item.bend_length_mm / 1000.0, 3),
                "hole_count": len(item.holes),
                "coating": item.coating,
                "coating_area_m2": money(item.coating_area_m2, 4),
                "keel_spacing_mm": money(item.keel_spacing, 1),
                "weld_length_m": money(item.weld_length_mm / 1000.0, 3),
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
                "cut": money(cut_hours, 4),
                "bend": money(bend_hours, 4),
                "punch": money(punch_hours, 4),
                "weld": money(weld_hours, 4),
                "coat": money(coat_hours, 4),
                "total": money(cut_hours + bend_hours + punch_hours + weld_hours + coat_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "coating_per_m2": coating_price,
                "keel_per_m": keel_price,
                "hanger_price": hanger_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }
