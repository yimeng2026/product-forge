"""实验室家具成本模型：台面面积、柜体面积、封边、五金、风机/管道与工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money, piece_line
from core.fab.nesting import sheet_counts

from .model import Item

QUOTE_CONTRACT = "quote.labfurniture@1.0.0"


class LabFurnitureCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        edge_price = float(pricing["edge_band_per_m"])
        hinge_price = float(pricing["hinge_price"])
        handle_price = float(pricing["handle_price"])
        fan_price = float(pricing["fan_price"])
        duct_price = float(pricing["duct_per_m"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials_by_id: dict[str, Any] = {}
        for item in items:
            for material in (item.worktop, item.body):
                if material is not None:
                    materials_by_id[material.id] = material

        materials: list[dict[str, Any]] = []
        for material in materials_by_id.values():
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
        edge_m = sum(item.edge_length_mm * item.quantity for item in items) / 1000.0
        weld_m = sum(item.weld_length_mm * item.quantity for item in items) / 1000.0
        holes = sum(len(item.holes) * item.quantity for item in items)
        hinges = sum(item.hinge_count * item.quantity for item in items)
        handles = sum(item.handle_count * item.quantity for item in items)
        fans = sum(item.fan_count * item.quantity for item in items)
        duct_m = sum(item.duct_length_m * item.quantity for item in items)
        worktop_m2 = sum(item.worktop_area_m2 * item.quantity for item in items)
        body_m2 = sum(item.body_area_m2 * item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        edge_hours = edge_m / float(process["edge_m_per_min"]) / 60.0
        cnc_hours = holes * float(process["cnc_minutes_per_hole"]) / 60.0
        weld_hours = weld_m / float(process["weld_speed_m_per_min"]) / 60.0
        assembly_hours = len(items) * float(process["assembly_minutes_per_item"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            role = "台面" if row["kind"] in ("epoxy", "phenolic", "ceramic", "ss304", "ss316", "pp") else "柜体"
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"{role}材料 {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        if edge_m > 0:
            lines.append(
                {
                    "id": "EDGE",
                    "label": "封边",
                    "detail": f"封边 {edge_m:.2f} m，条厚 {items[0].edge_band:g} mm",
                    "quantity": money(edge_m, 3),
                    "unit": "m",
                    "unit_price": edge_price,
                    "amount": money(edge_m * edge_price),
                }
            )
        if hinges:
            lines.append(piece_line("HINGE", "铰链", hinges, hinge_price, "只"))
        if handles:
            lines.append(piece_line("HANDLE", "拉手", handles, handle_price, "只"))
        if fans:
            lines.append(piece_line("FAN", "排风机", fans, fan_price, "台"))
        if duct_m > 0:
            lines.append(
                {
                    "id": "DUCT",
                    "label": "排风管道",
                    "detail": f"{duct_m:.2f} m 风管与弯头",
                    "quantity": money(duct_m, 3),
                    "unit": "m",
                    "unit_price": duct_price,
                    "amount": money(duct_m * duct_price),
                }
            )
        lines.append(labor_line("CUT", "开料", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if edge_hours > 0:
            lines.append(labor_line("EDGE-LABOR", "封边工时", f"{edge_m:.2f} m", edge_hours, labor))
        if cnc_hours > 0:
            lines.append(labor_line("CNC", "CNC 开孔", f"{holes} 个孔", cnc_hours, labor))
        if weld_hours > 0:
            lines.append(labor_line("WELD", "焊接", f"PP/不锈钢焊缝 {weld_m:.2f} m", weld_hours, labor))
        if assembly_hours > 0:
            lines.append(labor_line("ASSEMBLY", "装配", f"{len(items)} 种单件", assembly_hours, labor))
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
                "worktop_kind": item.worktop_kind,
                "worktop_thickness_mm": money(item.worktop_thickness),
                "body_kind": item.body_kind,
                "body_thickness_mm": money(item.body_thickness),
                "worktop_area_m2": money(item.worktop_area_m2, 4),
                "body_area_m2": money(item.body_area_m2, 4),
                "panel_weight_kg": money(item.panel_weight_kg, 4),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "edge_length_m": money(item.edge_length_mm / 1000.0, 3),
                "weld_length_m": money(item.weld_length_mm / 1000.0, 3),
                "hardware_sets": item.hardware_sets,
                "utility_count": item.utility_count,
                "fan_count": item.fan_count,
                "duct_length_m": money(item.duct_length_m, 3),
                "face_velocity_m_s": money(item.face_velocity, 4),
                "shelf_layers": item.shelf_layers,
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
                "edge": money(edge_hours, 4),
                "cnc": money(cnc_hours, 4),
                "weld": money(weld_hours, 4),
                "assembly": money(assembly_hours, 4),
                "total": money(cut_hours + edge_hours + cnc_hours + weld_hours + assembly_hours, 4),
            },
            "totals": {
                "worktop_area_m2": money(worktop_m2, 4),
                "body_area_m2": money(body_m2, 4),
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
                "handle_price": handle_price,
                "fan_price": fan_price,
                "duct_per_m": duct_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }
