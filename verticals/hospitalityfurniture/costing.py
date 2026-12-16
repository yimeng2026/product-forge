"""酒店家具成本模型：板材面积、饰面面积、人造石面积、不锈钢重量、五金与工时。"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money, piece_line
from core.fab.nesting import sheet_counts

from .model import Material, Item

QUOTE_CONTRACT = "quote.hospitalityfurniture@1.0.0"


class HospitalityFurnitureCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        edge_price = float(pricing["edge_band_per_m"])
        hinge_price = float(pricing["hinge_price"])
        slide_price = float(pricing["slide_price"])
        handle_price = float(pricing["handle_price"])
        paint_price = float(pricing["paint_per_m2"])
        glass_price = float(pricing["glass_per_m2"])
        steel_price = float(pricing["stainless_per_kg"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        part_materials: dict[str, Material] = {}
        for item in items:
            for part in item.parts:
                material = item.materials[part.material_id]
                part_materials[material.id] = material
        veneer_material = next((item.veneer for item in items), None)

        veneer_m2 = sum(item.veneer_area_m2 * item.quantity for item in items)
        materials: list[dict[str, Any]] = []
        for material in part_materials.values():
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            area = sheets * material.sheet_area_m2
            weight = area * (material.thickness / 1000.0) * material.density
            if material.is_steel:
                unit, unit_price, amount = "kg", steel_price, money(weight * steel_price)
            else:
                unit, unit_price, amount = "m²", material.price_per_m2, money(area * material.price_per_m2)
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
                    "weight_kg": money(weight, 3),
                    "unit": unit,
                    "unit_price": unit_price,
                    "amount": amount,
                }
            )
        if veneer_material is not None and veneer_m2 > 0:
            sheets = int(math.ceil(veneer_m2 / veneer_material.sheet_area_m2))
            weight = veneer_m2 * (veneer_material.thickness / 1000.0) * veneer_material.density
            materials.append(
                {
                    "material_id": veneer_material.id,
                    "name": veneer_material.name,
                    "kind": veneer_material.kind,
                    "thickness_mm": veneer_material.thickness,
                    "sheets": sheets,
                    "sheet_length_mm": money(veneer_material.sheet_length, 1),
                    "sheet_width_mm": money(veneer_material.sheet_width, 1),
                    "sheet_area_m2": money(veneer_material.sheet_area_m2, 4),
                    "sheet_weight_kg": money(veneer_material.sheet_weight_kg, 3),
                    "area_m2": money(veneer_m2, 4),
                    "weight_kg": money(weight, 3),
                    "unit": "m²",
                    "unit_price": veneer_material.price_per_m2,
                    "amount": money(veneer_m2 * veneer_material.price_per_m2),
                }
            )

        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        edge_m = sum(item.edge_length_mm * item.quantity for item in items) / 1000.0
        holes = sum(len(item.holes) * item.quantity for item in items)
        hinges = sum(item.hinge_count * item.quantity for item in items)
        slides = sum(item.drawer_count * item.quantity for item in items)
        handles = sum((item.door_count + item.drawer_count) * item.quantity for item in items)
        glass_m2 = sum(item.glass_area_m2 * item.quantity for item in items)
        hardware = hinges + slides + handles

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        edge_hours = edge_m / float(process["edge_m_per_min"]) / 60.0
        cnc_hours = holes * float(process["cnc_minutes_per_hole"]) / 60.0
        laminate_hours = veneer_m2 / float(process["laminate_m2_per_hour"])
        paint_hours = veneer_m2 / float(process["paint_m2_per_hour"])
        assembly_hours = sum(item.quantity for item in items) * float(process["assembly_minutes_per_item"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            role = {"stainless": "不锈钢", "veneer": "木饰面", "solid_surface": "人造石"}.get(row["kind"], "板材")
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"{role} {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张，{row['weight_kg']:.2f} kg",
                    "quantity": row["area_m2"] if row["unit"] == "m²" else row["weight_kg"],
                    "unit": row["unit"],
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        if edge_m > 0:
            lines.append(
                {
                    "id": "EDGE",
                    "label": "封边条",
                    "detail": f"封边 {edge_m:.2f} m，条厚 {items[0].edge_band:g} mm",
                    "quantity": money(edge_m, 3),
                    "unit": "m",
                    "unit_price": edge_price,
                    "amount": money(edge_m * edge_price),
                }
            )
        if hinges:
            lines.append(piece_line("HINGE", "铰链", hinges, hinge_price, "只"))
        if slides:
            lines.append(piece_line("SLIDE", "抽屉滑轨", slides, slide_price, "副"))
        if handles:
            lines.append(piece_line("HANDLE", "拉手", handles, handle_price, "只"))
        if glass_m2 > 0:
            lines.append(
                {
                    "id": "GLASS",
                    "label": "酒柜玻璃门",
                    "detail": f"{glass_m2:.2f} m² 钢化玻璃（按门板面积 75% 计）",
                    "quantity": money(glass_m2, 3),
                    "unit": "m²",
                    "unit_price": glass_price,
                    "amount": money(glass_m2 * glass_price),
                }
            )
        lines.append(labor_line("CUT", "开料", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if edge_hours > 0:
            lines.append(labor_line("EDGE-LABOR", "封边工时", f"{edge_m:.2f} m", edge_hours, labor))
        if cnc_hours > 0:
            lines.append(labor_line("CNC", "CNC 开孔", f"{holes} 个孔", cnc_hours, labor))
        if laminate_hours > 0:
            lines.append(labor_line("LAMINATE", "贴面工时", f"{veneer_m2:.2f} m² 木饰面", laminate_hours, labor))
        if paint_hours > 0:
            lines.append(
                {
                    "id": "PAINT",
                    "label": "油漆",
                    "detail": f"饰面油漆 {veneer_m2:.2f} m²",
                    "quantity": money(veneer_m2, 3),
                    "unit": "m²",
                    "unit_price": paint_price,
                    "amount": money(veneer_m2 * paint_price),
                }
            )
            lines.append(labor_line("PAINT-LABOR", "油漆工时", f"{veneer_m2:.2f} m²", paint_hours, labor))
        if assembly_hours > 0:
            lines.append(
                labor_line("ASSEMBLY", "组装", f"{sum(item.quantity for item in items)} 件", assembly_hours, labor)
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

        item_rows = [self._item_row(item) for item in items]

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "items": item_rows,
            "lines": lines,
            "process_hours": {
                "cut": money(cut_hours, 4),
                "edge": money(edge_hours, 4),
                "cnc": money(cnc_hours, 4),
                "laminate": money(laminate_hours, 4),
                "paint": money(paint_hours, 4),
                "assembly": money(assembly_hours, 4),
                "total": money(cut_hours + edge_hours + cnc_hours + laminate_hours + paint_hours + assembly_hours, 4),
            },
            "totals": {
                "board_area_m2": money(sum(item.board_area_m2 * item.quantity for item in items), 4),
                "solid_surface_area_m2": money(sum(item.solid_surface_area_m2 * item.quantity for item in items), 4),
                "veneer_area_m2": money(veneer_m2, 4),
                "stainless_weight_kg": money(sum(item.stainless_weight_kg * item.quantity for item in items), 4),
                "glass_area_m2": money(glass_m2, 4),
                "hardware_count": hardware,
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "edge_band_per_m": edge_price,
                "hinge_price": hinge_price,
                "slide_price": slide_price,
                "handle_price": handle_price,
                "paint_per_m2": paint_price,
                "glass_per_m2": glass_price,
                "stainless_per_kg": steel_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }

    @staticmethod
    def _item_row(item: Item) -> dict[str, Any]:
        row: dict[str, Any] = {
            "item_id": item.id,
            "name": item.name,
            "quantity": item.quantity,
            "category": item.category,
            "structure": item.structure,
            "body_kind": item.body.kind,
            "body_thickness_mm": money(item.body.thickness),
            "door_kind": item.door.kind,
            "door_thickness_mm": money(item.door.thickness),
            "board_area_m2": money(item.board_area_m2, 4),
            "solid_surface_area_m2": money(item.solid_surface_area_m2, 4),
            "veneer_area_m2": money(item.veneer_area_m2, 4),
            "glass_area_m2": money(item.glass_area_m2, 4),
            "panel_weight_kg": money(item.panel_weight_kg, 4),
            "weight_kg": money(item.weight_kg, 4),
            "total_weight_kg": money(item.weight_kg * item.quantity, 4),
            "part_count": len(item.parts),
            "edge_length_m": money(item.edge_length_mm / 1000.0, 3),
            "hardware_count": item.hardware_count,
            "door_count": item.door_count,
            "drawer_count": item.drawer_count,
        }
        if item.top is not None:
            row["top_kind"] = item.top.kind
            row["top_thickness_mm"] = money(item.top.thickness)
        return row
