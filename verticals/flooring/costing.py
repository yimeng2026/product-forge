"""地板/木饰面成本模型：板材、辅料（防潮垫/胶/踢脚线/扣条）与开料/开槽/封边/UV/倒角/装配。"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from core.fab.cost import labor_line, money
from core.fab.nesting import sheet_counts

from .model import Item

QUOTE_CONTRACT = "quote.flooring@1.0.0"


class FlooringCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        underlay_price = float(pricing["underlay_per_m2"])
        glue_price = float(pricing["glue_per_kg"])
        skirting_price = float(pricing["skirting_per_m"])
        transition_price = float(pricing["transition_per_m"])
        uv_price = float(pricing["uv_per_m2"])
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
                    "thickness_mm": money(material.thickness),
                    "surface": material.surface,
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

        coverage = sum(item.coverage_m2 * item.quantity for item in items)
        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        groove_m = sum(item.groove_length_mm * item.quantity for item in items) / 1000.0
        edge_band_m = sum(item.edge_band_length_mm * item.quantity for item in items) / 1000.0
        chamfer_m = sum(item.chamfer_length_mm * item.quantity for item in items) / 1000.0
        uv_m2 = sum(item.uv_area_m2 * item.quantity for item in items)
        underlay_m2 = coverage * 1.05
        glue_kg = sum(item.coverage_m2 * item.quantity * (0.15 if item.joint == "tongue" else 0.02) for item in items)
        skirting_m = sum(4.0 * math.sqrt(item.coverage_m2) * item.quantity for item in items)
        transition_m = sum(2.0 * 0.9 * item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        groove_hours = groove_m / float(process["groove_speed_m_per_min"]) / 60.0
        edge_band_hours = edge_band_m / float(process["edge_band_speed_m_per_min"]) / 60.0
        chamfer_hours = chamfer_m / float(process["chamfer_speed_m_per_min"]) / 60.0
        uv_hours = uv_m2 / float(process["uv_m2_per_hour"])
        assembly_hours = coverage / float(process["install_m2_per_hour"])

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"板材 {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['surface']}，{row['sheets']} 张板",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        lines.append(
            {
                "id": "UNDERLAY",
                "label": "防潮垫",
                "detail": f"{underlay_m2:.2f} m²（铺装面积 × 1.05）",
                "quantity": money(underlay_m2, 3),
                "unit": "m²",
                "unit_price": underlay_price,
                "amount": money(underlay_m2 * underlay_price),
            }
        )
        if glue_kg > 0:
            lines.append(
                {
                    "id": "GLUE",
                    "label": "胶粘剂",
                    "detail": f"{glue_kg:.2f} kg（企口 0.15 kg/m²、锁扣 0.02 kg/m²）",
                    "quantity": money(glue_kg, 3),
                    "unit": "kg",
                    "unit_price": glue_price,
                    "amount": money(glue_kg * glue_price),
                }
            )
        lines.append(
            {
                "id": "SKIRTING",
                "label": "踢脚线",
                "detail": f"{skirting_m:.2f} m（按房间周长 4√A 估算）",
                "quantity": money(skirting_m, 3),
                "unit": "m",
                "unit_price": skirting_price,
                "amount": money(skirting_m * skirting_price),
            }
        )
        lines.append(
            {
                "id": "TRANSITION",
                "label": "扣条",
                "detail": f"{transition_m:.2f} m（每个单件 2 根 0.9 m）",
                "quantity": money(transition_m, 3),
                "unit": "m",
                "unit_price": transition_price,
                "amount": money(transition_m * transition_price),
            }
        )
        lines.append(labor_line("CUT", "开料", f"锯切轮廓 {cut_m:.2f} m", cut_hours, labor))
        if groove_m > 0:
            lines.append(labor_line("GROOVE", "开槽", f"企口/锁扣 {groove_m:.2f} m", groove_hours, labor))
        if edge_band_m > 0:
            lines.append(labor_line("EDGE-BAND", "封边", f"封边条 {edge_band_m:.2f} m", edge_band_hours, labor))
        if uv_m2 > 0:
            lines.append(
                {
                    "id": "UV",
                    "label": "UV 涂装",
                    "detail": f"{uv_m2:.2f} m²（单面辊涂 + 固化）",
                    "quantity": money(uv_m2, 3),
                    "unit": "m²",
                    "unit_price": uv_price,
                    "amount": money(uv_m2 * uv_price),
                }
            )
        if chamfer_m > 0:
            lines.append(labor_line("CHAMFER", "倒角", f"倒角边 {chamfer_m:.2f} m", chamfer_hours, labor))
        if assembly_hours > 0:
            lines.append(
                labor_line(
                    "ASSEMBLY",
                    "铺装",
                    f"{coverage:.2f} m²，{float(process['install_m2_per_hour']):g} m²/h",
                    assembly_hours,
                    labor,
                )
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
                "category": item.category,
                "pattern": item.pattern,
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": money(item.thickness),
                "coverage_m2": money(item.coverage_m2, 4),
                "total_coverage_m2": money(item.total_coverage_m2, 4),
                "pieces": item.pieces,
                "order_pieces": item.order_pieces,
                "order_area_m2": money(item.order_area_m2, 6),
                "total_order_area_m2": money(item.total_order_area_m2, 6),
                "waste_rate": money(item.waste_rate, 4),
                "cut_length_m": money(item.cut_length_mm / 1000.0, 3),
                "groove_length_m": money(item.groove_length_mm / 1000.0, 3),
                "edge_band_length_m": money(item.edge_band_length_mm / 1000.0, 3),
                "uv_area_m2": money(item.uv_area_m2, 6),
                "chamfer_length_m": money(item.chamfer_length_mm / 1000.0, 3),
                "weight_kg": money(item.weight_kg, 4),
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
                "groove": money(groove_hours, 4),
                "edge_band": money(edge_band_hours, 4),
                "uv": money(uv_hours, 4),
                "chamfer": money(chamfer_hours, 4),
                "assembly": money(assembly_hours, 4),
                "total": money(
                    cut_hours + groove_hours + edge_band_hours + uv_hours + chamfer_hours + assembly_hours, 4
                ),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "underlay_per_m2": underlay_price,
                "glue_per_kg": glue_price,
                "skirting_per_m": skirting_price,
                "transition_per_m": transition_price,
                "uv_per_m2": uv_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }
