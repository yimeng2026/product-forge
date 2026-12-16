"""电气成套/配电柜成本模型：柜体板材、元件清单、铜排重量、线缆与装配/接线工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money
from core.fab.nesting import sheet_counts

from .model import Item

QUOTE_CONTRACT = "quote.switchgear@1.0.0"


class SwitchgearCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        busbar_price = float(pricing["busbar_per_kg"])
        cable_price = float(pricing["cable_per_m"])
        paint_price = float(pricing["paint_per_m2"])
        weld_price = float(pricing["weld_per_m"])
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
                    "finish": material.finish,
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
        weld_m = sum(item.weld_length_mm * item.quantity for item in items) / 1000.0
        paint_m2 = sum(item.paint_area_m2 * item.quantity for item in items)
        holes = sum(len(item.holes) * item.quantity for item in items)
        busbar_kg = sum(item.busbar.weight_kg * item.quantity for item in items)
        cable_m = sum(item.cable.length_m * item.quantity for item in items)
        component_total = sum(item.component_count * item.quantity for item in items)

        by_kind: dict[str, dict[str, Any]] = {}
        for item in items:
            for component in item.components:
                row = by_kind.setdefault(
                    component.kind,
                    {
                        "kind": component.kind,
                        "name": component.name,
                        "quantity": 0,
                        "unit_price": component.unit_price,
                    },
                )
                row["quantity"] += component.quantity * item.quantity

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        bend_hours = bend_m / float(process["bend_speed_m_per_min"]) / 60.0
        weld_hours = weld_m / float(process["weld_speed_m_per_min"]) / 60.0
        paint_hours = paint_m2 / float(process["paint_m2_per_hour"])
        assembly_hours = component_total * float(process["assembly_minutes_per_component"]) / 60.0
        wiring_hours = (component_total * float(process["wiring_minutes_per_component"]) + holes * 0.6) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"柜体板材 {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['finish']}，{row['sheets']} 张板",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        if busbar_kg > 0:
            lines.append(
                {
                    "id": "BUSBAR",
                    "label": "铜排",
                    "detail": f"{busbar_kg:.2f} kg（按截面积 × 长度 × 相数 × 8.96 g/cm³）",
                    "quantity": money(busbar_kg, 3),
                    "unit": "kg",
                    "unit_price": busbar_price,
                    "amount": money(busbar_kg * busbar_price),
                }
            )
        if cable_m > 0:
            lines.append(
                {
                    "id": "CABLE",
                    "label": "线缆",
                    "detail": f"{cable_m:.2f} m 柜内配线",
                    "quantity": money(cable_m, 3),
                    "unit": "m",
                    "unit_price": cable_price,
                    "amount": money(cable_m * cable_price),
                }
            )
        for kind, row in sorted(by_kind.items()):
            lines.append(
                {
                    "id": f"COMPONENT-{kind.upper()}",
                    "label": f"元件 {row['name']}",
                    "detail": f"{row['quantity']} 件",
                    "quantity": row["quantity"],
                    "unit": "件",
                    "unit_price": row["unit_price"],
                    "amount": money(row["quantity"] * row["unit_price"]),
                }
            )
        lines.append(labor_line("CUT", "激光切割", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if bend_m > 0:
            lines.append(labor_line("BEND", "折弯", f"折弯线 {bend_m:.2f} m", bend_hours, labor))
        if weld_m > 0:
            lines.append(
                {
                    "id": "WELD",
                    "label": "焊接",
                    "detail": f"焊缝 {weld_m:.2f} m（焊材与保护气）",
                    "quantity": money(weld_m, 3),
                    "unit": "m",
                    "unit_price": weld_price,
                    "amount": money(weld_m * weld_price),
                }
            )
            lines.append(labor_line("WELD-LABOR", "焊接工时", f"{weld_m:.2f} m，{float(process['weld_speed_m_per_min']):g} m/min", weld_hours, labor))
        if paint_m2 > 0:
            lines.append(
                {
                    "id": "PAINT",
                    "label": "喷涂",
                    "detail": f"{paint_m2:.2f} m²（双面，含前处理）",
                    "quantity": money(paint_m2, 3),
                    "unit": "m²",
                    "unit_price": paint_price,
                    "amount": money(paint_m2 * paint_price),
                }
            )
            lines.append(labor_line("PAINT-LABOR", "喷涂工时", f"{paint_m2:.2f} m²，{float(process['paint_m2_per_hour']):g} m²/h", paint_hours, labor))
        if assembly_hours > 0:
            lines.append(labor_line("ASSEMBLY", "装配", f"{component_total} 个元件安装位", assembly_hours, labor))
        if wiring_hours > 0:
            lines.append(labor_line("WIRING", "接线", f"{component_total} 个元件、{holes} 个孔", wiring_hours, labor))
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
                "thickness_mm": item.material.thickness,
                "flat_area_m2": money(item.flat_area_m2, 5),
                "panel_weight_kg": money(item.panel_weight_kg, 4),
                "total_panel_weight_kg": money(item.panel_weight_kg * item.quantity, 4),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "bend_length_m": money(item.bend_length_mm / 1000.0, 3),
                "weld_length_m": money(item.weld_length_mm / 1000.0, 3),
                "paint_area_m2": money(item.paint_area_m2, 4),
                "component_count": item.component_count,
                "heat_load_w": money(item.heat_load_w, 2),
                "busbar_weight_kg": money(item.busbar.weight_kg, 4),
                "cable_length_m": money(item.cable.length_m, 3),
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
                "weld": money(weld_hours, 4),
                "paint": money(paint_hours, 4),
                "assembly": money(assembly_hours, 4),
                "wiring": money(wiring_hours, 4),
                "total": money(cut_hours + bend_hours + weld_hours + paint_hours + assembly_hours + wiring_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "busbar_per_kg": busbar_price,
                "cable_per_m": cable_price,
                "paint_per_m2": paint_price,
                "weld_per_m": weld_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }
