"""养老家具成本模型：板材与人造石按面积、铝合金按米、五金按件，开料/封边/CNC/组装按工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money
from core.fab.nesting import sheet_counts

from .model import Item, Material

QUOTE_CONTRACT = "quote.seniorfurniture@1.0.0"

HARDWARE_LABEL = {
    "hinge": "阻尼铰链",
    "slide": "阻尼滑轨",
    "handle": "D 形大拉手",
    "bracket": "扶手支座",
}
HARDWARE_PRICE_KEY = {
    "hinge": "hinge_price",
    "slide": "slide_price",
    "handle": "handle_price",
    "bracket": "bracket_price",
}


class SeniorFurnitureCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in self._sheet_materials(items):
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            area = sheets * material.sheet_area_m2
            weight = area * (material.thickness / 1000.0) * material.density
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "thickness_mm": money(material.thickness),
                    "finish": material.finish,
                    "emission_grade": material.emission_grade,
                    "sheets": sheets,
                    "sheet_length_mm": money(material.sheet_length, 1),
                    "sheet_width_mm": money(material.sheet_width, 1),
                    "sheet_area_m2": money(material.sheet_area_m2, 4),
                    "sheet_weight_kg": money(material.sheet_weight_kg, 3),
                    "area_m2": money(area, 4),
                    "weight_kg": money(weight, 3),
                    "price_per_m2": material.price_per_m2,
                    "pricing_unit": "m²",
                    "billing_quantity": money(area, 4),
                    "unit_price": material.price_per_m2,
                    "amount": money(area * material.price_per_m2),
                }
            )

        auxiliary: list[dict[str, Any]] = []
        for material in self._profile_materials(items):
            length = sum(
                part.length_m * item.quantity
                for item in items
                for part in item.aluminum_parts
                if part.material_id == material.id
            )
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

        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        edge_band_m = sum(item.edge_band_length_mm * item.quantity for item in items) / 1000.0
        holes = sum(item.hole_count * item.quantity for item in items)
        pieces = sum(item.piece_count * item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        edge_band_hours = edge_band_m / float(process["edge_band_speed_m_per_min"]) / 60.0
        cnc_hours = holes * float(process["cnc_seconds_per_hole"]) / 3600.0
        assembly_hours = pieces * float(process["assembly_minutes_per_part"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"{'人造石' if row['kind'] == 'solid_surface' else '板材'} {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板，按面积计价",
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
                    "label": f"铝合金型材 {row['name']}",
                    "detail": f"{row['quantity']:.2f} m（扶手杆、立柱与踢脚条）",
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
            lines.append(
                labor_line("EDGE-BAND", "封边", f"封边条 {edge_band_m:.2f} m", edge_band_hours, labor)
            )
        if holes > 0:
            lines.append(
                labor_line("CNC", "CNC 钻孔", f"{holes} 个孔，{float(process['cnc_seconds_per_hole']):g} s/孔", cnc_hours, labor)
            )
        lines.append(labor_line("ASSEMBLY", "组装", f"{pieces} 块部件、{holes} 个孔位", assembly_hours, labor))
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
                "emission_grade": item.emission_grade,
                "width_mm": money(item.width),
                "depth_mm": money(item.depth),
                "height_mm": money(item.height),
                "worktop_height_mm": money(item.worktop_height),
                "knee_clearance_mm": money(item.knee_clearance),
                "shelf_count": item.shelf_count,
                "shelf_capacity_kg": money(item.shelf_capacity_kg),
                "cabinet_capacity_kg": money(item.cabinet_capacity_kg),
                "door_count": item.door_count,
                "door_height_mm": money(item.door_height),
                "hinge_count": item.hinge_count,
                "drawer_count": item.drawer_count,
                "corner_radius_mm": money(item.corner_radius),
                "eco_area_m2": money(item.eco_area_m2, 4),
                "moisture_area_m2": money(item.moisture_area_m2, 4),
                "stone_area_m2": money(item.stone_area_m2, 4),
                "flat_area_m2": money(item.flat_area_m2, 4),
                "board_weight_kg": money(item.board_weight_kg, 4),
                "stone_weight_kg": money(item.stone_weight_kg, 4),
                "aluminum_length_m": money(item.aluminum_length_m, 4),
                "aluminum_weight_kg": money(item.aluminum_weight_kg, 4),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "part_count": item.part_count,
                "piece_count": item.piece_count,
                "hole_count": item.hole_count,
                "hardware": item.hardware,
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
                "assembly": money(assembly_hours, 4),
                "total": money(cut_hours + edge_band_hours + cnc_hours + assembly_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "hinge_price": float(pricing["hinge_price"]),
                "slide_price": float(pricing["slide_price"]),
                "handle_price": float(pricing["handle_price"]),
                "bracket_price": float(pricing["bracket_price"]),
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }

    @staticmethod
    def _sheet_materials(items: Sequence[Item]) -> list[Material]:
        seen: dict[str, Material] = {}
        for item in items:
            for material in item.materials:
                if material.sheeted:
                    seen.setdefault(material.id, material)
        return list(seen.values())

    @staticmethod
    def _profile_materials(items: Sequence[Item]) -> list[Material]:
        seen: dict[str, Material] = {}
        for item in items:
            for material in item.materials:
                if material.kind == "aluminum":
                    seen.setdefault(material.id, material)
        return list(seen.values())
