"""木门/定制门成本模型：面积、封边米数、五金套数、油漆/贴面面积与工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.wooddoor@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


class WoodDoorCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        edge_price = float(pricing["edge_band_per_m"])
        hinge_price = float(pricing["hinge_price"])
        lock_price = float(pricing["lock_price"])
        roller_price = float(pricing["roller_price"])
        paint_price = float(pricing["paint_per_m2"])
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
        cnc_m = sum(item.cnc_length_mm * item.quantity for item in items) / 1000.0
        edge_m = sum(item.edge_length_mm * item.quantity for item in items) / 1000.0
        holes = sum(len(item.holes) * item.quantity for item in items)
        paint_m2 = sum(item.paint_area_m2 * item.quantity for item in items)
        hinges = sum(item.hinge_count * (2 if _double(item) else 1) * item.quantity for item in items)
        locks = sum(item.lock_count * item.quantity for item in items)
        rollers = sum(item.roller_count * item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        cnc_hours = cnc_m / float(process["cnc_speed_m_per_min"]) / 60.0
        drill_hours = holes * float(process["drill_minutes_per_hole"]) / 60.0
        edge_hours = edge_m / float(process["edge_band_m_per_min"]) / 60.0
        paint_hours = paint_m2 / float(process["paint_m2_per_hour"])
        assembly_hours = len(items) * float(process["assembly_minutes_per_item"]) / 60.0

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
        lines.append(_labor_line("CUT", "开料", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if cnc_hours > 0:
            lines.append(_labor_line("CNC", "CNC 镂铣", f"玻璃洞/百叶槽 {cnc_m:.2f} m", cnc_hours, labor))
        if drill_hours > 0:
            lines.append(
                {
                    "id": "DRILL",
                    "label": "钻孔",
                    "detail": f"{holes} 个五金孔",
                    "quantity": _round(drill_hours, 3),
                    "unit": "h",
                    "unit_price": labor,
                    "amount": _round(drill_hours * labor),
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
        if paint_m2 > 0:
            lines.append(
                {
                    "id": "PAINT",
                    "label": "油漆/贴面",
                    "detail": f"{paint_m2:.2f} m²（双面，扣除玻璃与百叶）",
                    "quantity": _round(paint_m2, 3),
                    "unit": "m²",
                    "unit_price": paint_price,
                    "amount": _round(paint_m2 * paint_price),
                }
            )
            lines.append(_labor_line("PAINT-LABOR", "油漆工时", f"{paint_m2:.2f} m²，{float(process['paint_m2_per_hour']):g} m²/h", paint_hours, labor))
        if hinges:
            lines.append(_hardware_line("HINGE", "铰链", hinges, hinge_price, "只"))
        if locks:
            lines.append(_hardware_line("LOCK", "锁具", locks, lock_price, "套"))
        if rollers:
            lines.append(_hardware_line("ROLLER", "滑轮", rollers, roller_price, "只"))
        if assembly_hours > 0:
            lines.append(_labor_line("ASSEMBLY", "组装与调试", f"{len(items)} 种单件", assembly_hours, labor))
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
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": item.material.thickness,
                "flat_area_m2": _round(item.flat_area_m2, 5),
                "panel_weight_kg": _round(item.panel_weight_kg, 4),
                "total_panel_weight_kg": _round(item.panel_weight_kg * item.quantity, 4),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "edge_length_m": _round(item.edge_length_mm / 1000.0, 3),
                "cut_length_m": _round(item.cut_length_mm / 1000.0, 3),
                "paint_area_m2": _round(item.paint_area_m2, 4),
                "hinge_count": item.hinge_count,
                "lock_count": item.lock_count,
                "roller_count": item.roller_count,
                "hardware_sets": item.hardware_sets,
                "glass_area_m2": _round(item.glass.area_m2, 4) if item.glass else 0.0,
                "core_thickness_mm": _round(item.core.thickness, 2) if item.core else 0.0,
                "louver_slats": item.louver.slat_count if item.louver else 0,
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
                "cnc": _round(cnc_hours, 4),
                "drill": _round(drill_hours, 4),
                "edge": _round(edge_hours, 4),
                "paint": _round(paint_hours, 4),
                "assembly": _round(assembly_hours, 4),
                "total": _round(cut_hours + cnc_hours + drill_hours + edge_hours + paint_hours + assembly_hours, 4),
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
                "lock_price": lock_price,
                "roller_price": roller_price,
                "paint_per_m2": paint_price,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }


def _double(item: Item) -> bool:
    from .model import CATEGORY_SPEC

    return bool(CATEGORY_SPEC[item.category].get("double_hinge"))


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


def _hardware_line(line_id: str, label: str, quantity: int, price: float, unit: str) -> dict[str, Any]:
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
