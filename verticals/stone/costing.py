"""石材/玻璃成本模型：面积计材料、边缘米数、开孔个数、切割工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.cost import money
from core.fab.nesting import sheet_counts

from .model import Piece

QUOTE_CONTRACT = "quote.stone@1.0.0"


class StoneCostModel:
    def cost(self, design: Mapping[str, Any], pieces: Sequence[Piece], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor_rate = float(pricing["labor_rate_per_hour"])
        edge_prices: Mapping[str, float] = pricing["edge_price_per_m"]
        cutout_prices: Mapping[str, float] = pricing["cutout_price"]
        hole_price = float(pricing["hole_price"])
        chamfer_price = float(pricing["chamfer_per_m"])
        setup_price = float(pricing["setup_per_piece"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in {piece.material.id: piece.material for piece in pieces}.values():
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
                    "sheet_area_m2": money(material.sheet_area_m2, 4),
                    "area_m2": money(area, 4),
                    "weight_kg": money(area * (material.thickness / 1000.0) * material.density, 3),
                    "price_per_m2": material.price_per_m2,
                    "amount": money(area * material.price_per_m2),
                }
            )

        edge_m: dict[str, float] = {}
        cutout_counts: dict[str, int] = {}
        hole_count = 0
        chamfer_m = 0.0
        cut_m = 0.0
        polish_m = 0.0
        for piece in pieces:
            if piece.profiled_edges:
                edge_m[piece.edge_profile] = edge_m.get(piece.edge_profile, 0.0) + piece.profiled_length_mm * piece.quantity / 1000.0
            for cutout in piece.cutouts:
                cutout_counts[cutout.kind] = cutout_counts.get(cutout.kind, 0) + piece.quantity
            hole_count += len(piece.holes) * piece.quantity
            chamfer_m += piece.chamfer_length_mm * piece.quantity / 1000.0
            cut_m += piece.cut_length_mm * piece.quantity / 1000.0
            polish_m += piece.profiled_length_mm * piece.quantity / 1000.0

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        polish_hours = polish_m * float(process["polish_minutes_per_m"]) / 60.0
        chamfer_hours = chamfer_m * float(process["chamfer_minutes_per_m"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"材料 {row['name']}",
                    "detail": f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板，{row['area_m2']:.2f} m²",
                    "quantity": row["area_m2"],
                    "unit": "m²",
                    "unit_price": row["price_per_m2"],
                    "amount": row["amount"],
                }
            )
        for profile, meters in sorted(edge_m.items()):
            price = float(edge_prices[profile])
            lines.append(
                {
                    "id": f"EDGE-{profile}",
                    "label": f"边缘造型 {profile}",
                    "detail": f"{meters:.2f} m",
                    "quantity": money(meters, 3),
                    "unit": "m",
                    "unit_price": price,
                    "amount": money(meters * price),
                }
            )
        for kind, count in sorted(cutout_counts.items()):
            price = float(cutout_prices[kind])
            lines.append(
                {
                    "id": f"CUTOUT-{kind}",
                    "label": f"开孔 {kind}",
                    "detail": f"{count} 个",
                    "quantity": count,
                    "unit": "个",
                    "unit_price": price,
                    "amount": money(count * price),
                }
            )
        if hole_count:
            lines.append(
                {
                    "id": "HOLE",
                    "label": "圆孔",
                    "detail": f"{hole_count} 个",
                    "quantity": hole_count,
                    "unit": "个",
                    "unit_price": hole_price,
                    "amount": money(hole_count * hole_price),
                }
            )
        if chamfer_m > 0:
            lines.append(
                {
                    "id": "CHAMFER",
                    "label": "倒角",
                    "detail": f"{chamfer_m:.2f} m",
                    "quantity": money(chamfer_m, 3),
                    "unit": "m",
                    "unit_price": chamfer_price,
                    "amount": money(chamfer_m * chamfer_price),
                }
            )
        lines.append(
            {
                "id": "CUT",
                "label": "切割",
                "detail": f"切割长度 {cut_m:.2f} m，速度 {float(process['cut_speed_m_per_min']):g} m/min",
                "quantity": money(cut_hours, 3),
                "unit": "h",
                "unit_price": labor_rate,
                "amount": money(cut_hours * labor_rate),
            }
        )
        lines.append(
            {
                "id": "SETUP",
                "label": "装夹与放样",
                "detail": f"{len(pieces)} 种单件",
                "quantity": len(pieces),
                "unit": "次",
                "unit_price": setup_price,
                "amount": money(len(pieces) * setup_price),
            }
        )

        direct = money(sum(line["amount"] for line in lines))
        overhead = money(direct * float(pricing["overhead_rate"]))
        margin = money((direct + overhead) * float(pricing["margin_rate"]))
        tax = money((direct + overhead + margin) * float(pricing["tax_rate"]))
        total = money(direct + overhead + margin + tax)

        piece_rows = [
            {
                "piece_id": piece.id,
                "name": piece.name,
                "quantity": piece.quantity,
                "material_id": piece.material.id,
                "kind": piece.material.kind,
                "thickness_mm": piece.material.thickness,
                "width_mm": money(piece.width, 2),
                "height_mm": money(piece.height, 2),
                "area_m2": money(piece.area_m2, 5),
                "weight_kg": money(piece.weight_kg, 4),
                "total_weight_kg": money(piece.weight_kg * piece.quantity, 4),
                "edge_profile": piece.edge_profile,
                "profiled_length_m": money(piece.profiled_length_mm / 1000.0, 3),
                "cutouts": len(piece.cutouts),
                "holes": len(piece.holes),
                "chamfers": len(piece.chamfers),
            }
            for piece in pieces
        ]

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "pieces": piece_rows,
            "lines": lines,
            "process_hours": {
                "cut": money(cut_hours, 4),
                "polish": money(polish_hours, 4),
                "chamfer": money(chamfer_hours, 4),
                "total": money(cut_hours + polish_hours + chamfer_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor_rate,
                "hole_price": hole_price,
                "chamfer_per_m": chamfer_price,
                "setup_per_piece": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }
