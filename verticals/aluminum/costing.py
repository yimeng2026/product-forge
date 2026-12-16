"""铝型材/门窗成本模型：型材按重量、玻璃与窗台板按面积、五金按套、结构胶按米与工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money
from core.fab.nesting import sheet_counts

from .model import GlassMaterial, Item, PanelMaterial

QUOTE_CONTRACT = "quote.aluminum@1.0.0"


class AluminumCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        cleat_price = float(pricing["corner_cleat_each"])
        glue_price = float(pricing["structural_glue_per_m"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        glass_materials = {item.glass.id: item.glass for item in items if isinstance(item.glass, GlassMaterial)}
        panel_materials = {item.panel.id: item.panel for item in items if isinstance(item.panel, PanelMaterial)}
        for material_id, sheets in sorted(counts.items()):
            material = glass_materials.get(material_id) or panel_materials.get(material_id)
            if material is None:
                continue
            area = sheets * material.sheet_area_m2
            if isinstance(material, GlassMaterial):
                weight = area * (material.total_thickness / 1000.0) * material.density
                thickness = material.pane_thickness
            else:
                weight = area * (material.thickness / 1000.0) * material.density
                thickness = material.thickness
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": "glass" if isinstance(material, GlassMaterial) else "panel",
                    "thickness_mm": money(thickness),
                    "sheet_length_mm": money(material.sheet_length, 1),
                    "sheet_width_mm": money(material.sheet_width, 1),
                    "sheets": sheets,
                    "sheet_area_m2": money(material.sheet_area_m2, 4),
                    "sheet_weight_kg": money(material.sheet_weight_kg, 3),
                    "area_m2": money(area, 4),
                    "weight_kg": money(weight, 3),
                    "price_per_m2": material.price_per_m2,
                    "amount": money(area * material.price_per_m2),
                }
            )

        profile_groups: dict[str, dict[str, Any]] = {}
        for item in items:
            row = profile_groups.setdefault(
                item.profile.id,
                {
                    "name": item.profile.name,
                    "series": item.profile.series,
                    "alloy": item.profile.alloy,
                    "wall_thickness_mm": item.profile.wall_thickness,
                    "price_per_kg": item.profile.price_per_kg,
                    "length_m": 0.0,
                    "weight_kg": 0.0,
                },
            )
            row["length_m"] += item.profile_length_m * item.quantity
            row["weight_kg"] += item.profile_weight_kg * item.quantity

        length_m = sum(item.profile_length_m * item.quantity for item in items)
        profile_kg = sum(item.profile_weight_kg * item.quantity for item in items)
        glass_m2 = sum(item.glass_area_m2 * item.quantity for item in items)
        panel_m2 = sum(item.panel_area_m2 * item.quantity for item in items)
        hardware_sets = sum(item.hardware_count * item.quantity for item in items)
        cleats = sum(item.corner_cleats * item.quantity for item in items)
        holes = sum(len(item.holes) * item.quantity for item in items)
        sashes = sum((item.sash_count if item.sash_count else item.pane_count) * item.quantity for item in items)
        glue_m = sum(
            sum(pane.perimeter_mm for pane in item.panes) * item.quantity / 1000.0
            for item in items
            if item.category == "curtain_wall"
        )

        by_hardware: dict[str, dict[str, Any]] = {}
        for item in items:
            for row in item.hardware:
                target = by_hardware.setdefault(
                    row.kind,
                    {"name": row.name, "unit": row.unit, "unit_price": row.unit_price, "quantity": 0},
                )
                target["quantity"] += row.quantity * item.quantity

        cut_hours = length_m / float(process["cut_speed_m_per_min"]) / 60.0
        drill_hours = holes * float(process["drill_minutes_per_hole"]) / 60.0
        crimp_hours = cleats * float(process["corner_crimp_minutes"]) / 60.0
        assembly_hours = sashes * float(process["assembly_minutes_per_sash"]) / 60.0
        hardware_hours = hardware_sets * float(process["hardware_minutes_per_set"]) / 60.0

        lines: list[dict[str, Any]] = []
        for material_id, row in sorted(profile_groups.items()):
            lines.append(
                {
                    "id": f"PROFILE-{material_id}",
                    "label": f"铝型材 {row['name']}",
                    "detail": f"{row['series']} 系列 {row['alloy']} 壁厚 {row['wall_thickness_mm']:g} mm，"
                    f"{row['length_m']:.2f} m，{row['weight_kg']:.3f} kg",
                    "quantity": money(row["weight_kg"], 3),
                    "unit": "kg",
                    "unit_price": row["price_per_kg"],
                    "amount": money(row["weight_kg"] * row["price_per_kg"]),
                }
            )
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"{'玻璃' if row['kind'] == 'glass' else '窗台板'} {row['name']}",
                    "detail": f"{row['sheets']} 张 {row['sheet_length_mm']:g}×{row['sheet_width_mm']:g} 板，"
                    f"折合 {row['area_m2']:.3f} m²",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        for kind, row in sorted(by_hardware.items()):
            lines.append(
                {
                    "id": f"HARDWARE-{kind.upper()}",
                    "label": f"五金 {row['name']}",
                    "detail": f"{row['quantity']} {row['unit']}",
                    "quantity": row["quantity"],
                    "unit": row["unit"],
                    "unit_price": row["unit_price"],
                    "amount": money(row["quantity"] * row["unit_price"]),
                }
            )
        if cleats > 0:
            lines.append(
                {
                    "id": "CORNER-CLEAT",
                    "label": "组角角码",
                    "detail": f"{cleats} 个（每个 45° 组角一个）",
                    "quantity": cleats,
                    "unit": "个",
                    "unit_price": cleat_price,
                    "amount": money(cleats * cleat_price),
                }
            )
        if glue_m > 0:
            lines.append(
                {
                    "id": "STRUCTURAL-GLUE",
                    "label": "幕墙结构胶",
                    "detail": f"{glue_m:.2f} m 胶缝（宽度按风载与玻璃尺寸计算）",
                    "quantity": money(glue_m, 3),
                    "unit": "m",
                    "unit_price": glue_price,
                    "amount": money(glue_m * glue_price),
                }
            )
        lines.append(labor_line("CUT", "型材切割", f"{length_m:.2f} m，{float(process['cut_speed_m_per_min']):g} m/min", cut_hours, labor))
        lines.append(labor_line("DRILL", "铣孔", f"{holes} 个排水孔/五金孔", drill_hours, labor))
        if cleats > 0:
            lines.append(labor_line("CRIMP", "组角", f"{cleats} 个角码", crimp_hours, labor))
        if sashes > 0:
            lines.append(labor_line("ASSEMBLY", "装配", f"{sashes} 樘扇/玻璃", assembly_hours, labor))
        if hardware_sets > 0:
            lines.append(labor_line("HARDWARE-INSTALL", "五金安装", f"{hardware_sets} 套五金", hardware_hours, labor))
        lines.append(
            {
                "id": "SETUP",
                "label": "下料与装夹",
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
                "category": item.category,
                "opening": item.opening,
                "quantity": item.quantity,
                "profile_material_id": item.profile.id,
                "profile_series": item.profile.series,
                "profile_length_m": money(item.profile_length_m, 4),
                "profile_weight_kg": money(item.profile_weight_kg, 4),
                "total_profile_weight_kg": money(item.profile_weight_kg * item.quantity, 4),
                "glass_area_m2": money(item.glass_area_m2, 6),
                "total_glass_area_m2": money(item.glass_area_m2 * item.quantity, 6),
                "panel_area_m2": money(item.panel_area_m2, 6),
                "total_panel_area_m2": money(item.panel_area_m2 * item.quantity, 6),
                "glass_weight_kg": money(item.glass_weight_kg, 4),
                "panel_weight_kg": money(item.panel_weight_kg, 4),
                "weight_kg": money(item.weight_kg, 4),
                "total_weight_kg": money(item.weight_kg * item.quantity, 4),
                "hardware_count": item.hardware_count,
                "corner_cleats": item.corner_cleats,
                "pane_count": item.pane_count,
                "drain_hole_count": item.drain_hole_count,
                "wind_pressure_kpa": money(item.wind_pressure_kpa, 4),
                "profile_deflection_mm": money(item.profile_deflection, 4),
                "glass_deflection_mm": money(item.glass_deflection, 4),
                "water_tightness_grade": item.water_grade,
                "air_tightness_grade": item.air_grade,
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
                "drill": money(drill_hours, 4),
                "crimp": money(crimp_hours, 4),
                "assembly": money(assembly_hours, 4),
                "hardware": money(hardware_hours, 4),
                "total": money(cut_hours + drill_hours + crimp_hours + assembly_hours + hardware_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "totals": {
                "profile_length_m": money(length_m, 4),
                "profile_weight_kg": money(profile_kg, 4),
                "glass_area_m2": money(glass_m2, 6),
                "panel_area_m2": money(panel_m2, 6),
                "hardware_sets": hardware_sets,
                "corner_cleats": cleats,
                "structural_glue_m": money(glue_m, 3),
            },
            "rates": {
                "labor_rate_per_hour": labor,
                "corner_cleat_each": cleat_price,
                "structural_glue_per_m": glue_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }
