"""办公家具成本模型：板材面积、钢件重量、布艺面积、铝型材米数、五金与工序工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money
from core.fab.nesting import sheet_counts

from .model import Item

QUOTE_CONTRACT = "quote.officefurniture@1.0.0"

HARDWARE_LABEL = {
    "hinge": "铰链",
    "slide": "滑轨",
    "lock": "锁具",
    "cable_box": "走线盒",
    "bracket": "折叠机构",
    "lift": "升降立柱",
}
HARDWARE_PRICE_KEY = {
    "hinge": "hinge_price",
    "slide": "slide_price",
    "lock": "lock_price",
    "cable_box": "cable_box_price",
    "bracket": "bracket_price",
    "lift": "lift_set_price",
}


class OfficeFurnitureCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        steel_price = float(pricing["steel_per_kg"])
        paint_price = float(pricing["paint_per_m2"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in self._sheet_materials(items):
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            area = sheets * material.sheet_area_m2
            weight = area * (material.thickness / 1000.0) * material.density
            if material.kind == "steel":
                unit, billing, unit_price = "kg", weight, steel_price
            else:
                unit, billing, unit_price = "m²", area, material.price_per_m2
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "thickness_mm": money(material.thickness),
                    "finish": material.finish,
                    "fire_rating": material.fire_rating,
                    "sheets": sheets,
                    "sheet_length_mm": money(material.sheet_length, 1),
                    "sheet_width_mm": money(material.sheet_width, 1),
                    "sheet_area_m2": money(material.sheet_area_m2, 4),
                    "sheet_weight_kg": money(material.sheet_weight_kg, 3),
                    "area_m2": money(area, 4),
                    "weight_kg": money(weight, 3),
                    "price_per_m2": material.price_per_m2,
                    "pricing_unit": unit,
                    "billing_quantity": money(billing, 4),
                    "unit_price": unit_price,
                    "amount": money(billing * unit_price),
                }
            )

        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        edge_band_m = sum(item.edge_band_length_mm * item.quantity for item in items) / 1000.0
        bend_m = sum(item.bend_length_mm * item.quantity for item in items) / 1000.0
        paint_m2 = sum(item.paint_area_m2 * item.quantity for item in items)
        holes = sum(item.hole_count * item.quantity for item in items)
        parts_count = sum(len(item.parts) * item.quantity for item in items)

        auxiliary: list[dict[str, Any]] = []
        for material in self._aux_materials(items):
            if material.kind == "fabric":
                area = sum(item.fabric_area_m2 * item.quantity for item in items if self._uses(item, material.id))
                if area <= 0:
                    continue
                auxiliary.append(
                    {
                        "material_id": material.id,
                        "name": material.name,
                        "kind": material.kind,
                        "quantity": money(area, 4),
                        "unit": "m²",
                        "unit_price": material.price_per_m2,
                        "amount": money(area * material.price_per_m2),
                    }
                )
            else:
                length = sum(item.aluminum_length_m * item.quantity for item in items if self._uses(item, material.id))
                if length <= 0:
                    continue
                auxiliary.append(
                    {
                        "material_id": material.id,
                        "name": material.name,
                        "kind": material.kind,
                        "quantity": money(length, 4),
                        "unit": "m",
                        "unit_price": material.price_per_m,
                        "amount": money(length * material.price_per_m),
                    }
                )

        hardware_counts: dict[str, int] = {}
        for item in items:
            for kind, count in item.hardware.items():
                hardware_counts[kind] = hardware_counts.get(kind, 0) + count * item.quantity
        hardware: list[dict[str, Any]] = []
        for kind, count in sorted(hardware_counts.items()):
            if count <= 0:
                continue
            price = float(pricing[HARDWARE_PRICE_KEY[kind]])
            hardware.append(
                {
                    "kind": kind,
                    "name": HARDWARE_LABEL[kind],
                    "quantity": count,
                    "unit_price": price,
                    "amount": money(count * price),
                }
            )

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        edge_band_hours = edge_band_m / float(process["edge_band_speed_m_per_min"]) / 60.0
        cnc_hours = holes * float(process["cnc_seconds_per_hole"]) / 3600.0
        bend_hours = bend_m / float(process["bend_speed_m_per_min"]) / 60.0
        paint_hours = paint_m2 / float(process["paint_m2_per_hour"])
        assembly_hours = parts_count * float(process["assembly_minutes_per_part"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"{'钢制' if row['kind'] == 'steel' else '板材'} {row['name']}",
                    "detail": (
                        f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板，"
                        f"按{row['pricing_unit']}计价"
                    ),
                    "quantity": row["billing_quantity"],
                    "unit": row["pricing_unit"],
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        for row in auxiliary:
            lines.append(
                {
                    "id": f"AUX-{row['material_id']}",
                    "label": f"{'布艺' if row['kind'] == 'fabric' else '铝型材'} {row['name']}",
                    "detail": f"{row['quantity']:.2f} {row['unit']}",
                    "quantity": row["quantity"],
                    "unit": row["unit"],
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        for row in hardware:
            lines.append(
                {
                    "id": f"HARDWARE-{row['kind'].upper()}",
                    "label": f"五金 {row['name']}",
                    "detail": f"{row['quantity']} 件",
                    "quantity": row["quantity"],
                    "unit": "件",
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        lines.append(labor_line("CUT", "开料", f"锯切轮廓 {cut_m:.2f} m", cut_hours, labor))
        if edge_band_m > 0:
            lines.append(labor_line("EDGE-BAND", "封边", f"封边条 {edge_band_m:.2f} m", edge_band_hours, labor))
        if holes > 0:
            lines.append(labor_line("CNC", "CNC 钻孔", f"{holes} 个孔，{float(process['cnc_seconds_per_hole']):g} s/孔", cnc_hours, labor))
        if bend_m > 0:
            lines.append(labor_line("BEND", "折弯", f"折弯线 {bend_m:.2f} m", bend_hours, labor))
        if paint_m2 > 0:
            lines.append(
                {
                    "id": "PAINT",
                    "label": "喷涂",
                    "detail": f"{paint_m2:.2f} m²（钢件双面，含前处理）",
                    "quantity": money(paint_m2, 3),
                    "unit": "m²",
                    "unit_price": paint_price,
                    "amount": money(paint_m2 * paint_price),
                }
            )
            lines.append(labor_line("PAINT-LABOR", "喷涂工时", f"{paint_m2:.2f} m²，{float(process['paint_m2_per_hour']):g} m²/h", paint_hours, labor))
        lines.append(labor_line("ASSEMBLY", "组装", f"{parts_count} 块部件、{holes} 个孔位", assembly_hours, labor))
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
                "category": item.category,
                "structure": item.structure,
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": money(item.thickness),
                "fire_rating": item.fire_rating,
                "board_area_m2": money(item.board_area_m2, 4),
                "steel_area_m2": money(item.steel_area_m2, 4),
                "steel_weight_kg": money(item.steel_weight_kg, 4),
                "fabric_area_m2": money(item.fabric_area_m2, 4),
                "aluminum_length_m": money(item.aluminum_length_m, 4),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "hole_count": item.hole_count,
                "shelf_count": item.shelf_count,
                "shelf_capacity_kg": money(item.shelf_capacity_kg),
                "cabinet_capacity_kg": money(item.cabinet_capacity_kg),
                "hinge_count": item.hardware["hinge"],
                "slide_count": item.hardware["slide"],
                "lock_count": item.hardware["lock"],
                "cable_box_count": item.hardware["cable_box"],
                "knee_clearance_height_mm": money(item.knee_clearance_height),
                "knee_clearance_width_mm": money(item.knee_clearance_width),
                "corner_radius_mm": money(item.corner_radius),
            }
            for item in items
        ]

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "auxiliary": auxiliary,
            "hardware": hardware,
            "items": item_rows,
            "lines": lines,
            "process_hours": {
                "cut": money(cut_hours, 4),
                "edge_band": money(edge_band_hours, 4),
                "cnc": money(cnc_hours, 4),
                "bend": money(bend_hours, 4),
                "paint": money(paint_hours, 4),
                "assembly": money(assembly_hours, 4),
                "total": money(cut_hours + edge_band_hours + cnc_hours + bend_hours + paint_hours + assembly_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "steel_per_kg": steel_price,
                "paint_per_m2": paint_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }

    @staticmethod
    def _sheet_materials(items: Sequence[Item]):
        seen: dict[str, Any] = {}
        for item in items:
            for material in item.materials:
                if material.sheeted:
                    seen.setdefault(material.id, material)
        return list(seen.values())

    @staticmethod
    def _aux_materials(items: Sequence[Item]):
        seen: dict[str, Any] = {}
        for item in items:
            for material in item.materials:
                if material.kind in ("fabric", "aluminum"):
                    seen.setdefault(material.id, material)
        return list(seen.values())

    @staticmethod
    def _uses(item: Item, material_id: str) -> bool:
        return any(material.id == material_id for material in item.materials)
