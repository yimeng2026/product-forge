"""实验室家具成本模型：台面面积、柜体面积、封边、五金、风机/管道与工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.labfurniture@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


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
                    "sheet_length_mm": _round(material.sheet_length, 1),
                    "sheet_width_mm": _round(material.sheet_width, 1),
                    "sheet_area_m2": _round(material.sheet_area_m2, 4),
                    "sheet_weight_kg": _round(material.sheet_weight_kg, 3),
                    "area_m2": _round(area, 4),
                    "weight_kg": _round(area * (material.thickness / 1000.0) * material.density, 3),
                    "price_per_m2": material.price_per_m2,
                    "amount": _round(area * material.price_per_m2),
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
                    "quantity": _round(edge_m, 3),
                    "unit": "m",
                    "unit_price": edge_price,
                    "amount": _round(edge_m * edge_price),
                }
            )
        if hinges:
            lines.append(_piece_line("HINGE", "铰链", hinges, hinge_price, "只"))
        if handles:
            lines.append(_piece_line("HANDLE", "拉手", handles, handle_price, "只"))
        if fans:
            lines.append(_piece_line("FAN", "排风机", fans, fan_price, "台"))
        if duct_m > 0:
            lines.append(
                {
                    "id": "DUCT",
                    "label": "排风管道",
                    "detail": f"{duct_m:.2f} m 风管与弯头",
                    "quantity": _round(duct_m, 3),
                    "unit": "m",
                    "unit_price": duct_price,
                    "amount": _round(duct_m * duct_price),
                }
            )
        lines.append(_labor_line("CUT", "开料", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if edge_hours > 0:
            lines.append(_labor_line("EDGE-LABOR", "封边工时", f"{edge_m:.2f} m", edge_hours, labor))
        if cnc_hours > 0:
            lines.append(_labor_line("CNC", "CNC 开孔", f"{holes} 个孔", cnc_hours, labor))
        if weld_hours > 0:
            lines.append(_labor_line("WELD", "焊接", f"PP/不锈钢焊缝 {weld_m:.2f} m", weld_hours, labor))
        if assembly_hours > 0:
            lines.append(_labor_line("ASSEMBLY", "装配", f"{len(items)} 种单件", assembly_hours, labor))
        lines.append(
            {
                "id": "SETUP",
                "label": "排版与装夹",
                "detail": f"{len(items)} 种单件",
                "quantity": len(items),
                "unit": "次",
                "unit_price": setup_price,
                "amount": _round(len(items) * setup_price),
            }
        )

        direct = _round(sum(line["amount"] for line in lines))
        overhead = _round(direct * float(pricing["overhead_rate"]))
        margin = _round((direct + overhead) * float(pricing["margin_rate"]))
        tax = _round((direct + overhead + margin) * float(pricing["tax_rate"]))
        total = _round(direct + overhead + margin + tax)

        item_rows = [
            {
                "item_id": item.id,
                "name": item.name,
                "quantity": item.quantity,
                "category": item.category,
                "structure": item.structure,
                "worktop_kind": item.worktop_kind,
                "worktop_thickness_mm": _round(item.worktop_thickness),
                "body_kind": item.body_kind,
                "body_thickness_mm": _round(item.body_thickness),
                "worktop_area_m2": _round(item.worktop_area_m2, 4),
                "body_area_m2": _round(item.body_area_m2, 4),
                "panel_weight_kg": _round(item.panel_weight_kg, 4),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "edge_length_m": _round(item.edge_length_mm / 1000.0, 3),
                "weld_length_m": _round(item.weld_length_mm / 1000.0, 3),
                "hardware_sets": item.hardware_sets,
                "utility_count": item.utility_count,
                "fan_count": item.fan_count,
                "duct_length_m": _round(item.duct_length_m, 3),
                "face_velocity_m_s": _round(item.face_velocity, 4),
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
                "cut": _round(cut_hours, 4),
                "edge": _round(edge_hours, 4),
                "cnc": _round(cnc_hours, 4),
                "weld": _round(weld_hours, 4),
                "assembly": _round(assembly_hours, 4),
                "total": _round(cut_hours + edge_hours + cnc_hours + weld_hours + assembly_hours, 4),
            },
            "totals": {
                "worktop_area_m2": _round(worktop_m2, 4),
                "body_area_m2": _round(body_m2, 4),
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


def _labor_line(line_id: str, label: str, detail: str, hours: float, labor: float) -> dict[str, Any]:
    return {
        "id": line_id,
        "label": label,
        "detail": detail,
        "quantity": _round(hours, 3),
        "unit": "h",
        "unit_price": labor,
        "amount": _round(hours * labor),
    }


def _piece_line(line_id: str, label: str, quantity: int, price: float, unit: str) -> dict[str, Any]:
    return {
        "id": line_id,
        "label": label,
        "detail": f"{quantity} {unit}",
        "quantity": quantity,
        "unit": unit,
        "unit_price": price,
        "amount": _round(quantity * price),
    }


def render_quote_md(quote: Mapping[str, Any]) -> str:
    lines = [
        f"# 报价单：{quote['project']}",
        "",
        f"币种：{quote['currency']}　合计：**{quote['total']:,.2f}**",
        "",
        "| 项目 | 数量 | 单位 | 单价 | 金额 |",
        "| --- | ---: | --- | ---: | ---: |",
    ]
    for line in quote["lines"]:
        lines.append(f"| {line['label']} | {line['quantity']:g} | {line['unit']} | {line['unit_price']:,.2f} | {line['amount']:,.2f} |")
    lines += [
        "",
        f"- 直接成本：{quote['direct_cost']:,.2f}",
        f"- 管理费：{quote['overhead']:,.2f}",
        f"- 毛利：{quote['margin']:,.2f}",
        f"- 税：{quote['tax']:,.2f}",
        f"- 合计：{quote['total']:,.2f}",
        "",
    ]
    return "\n".join(lines)
