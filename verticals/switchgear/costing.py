"""电气成套/配电柜成本模型：柜体板材、元件清单、铜排重量、线缆与装配/接线工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.switchgear@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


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
                    "quantity": _round(busbar_kg, 3),
                    "unit": "kg",
                    "unit_price": busbar_price,
                    "amount": _round(busbar_kg * busbar_price),
                }
            )
        if cable_m > 0:
            lines.append(
                {
                    "id": "CABLE",
                    "label": "线缆",
                    "detail": f"{cable_m:.2f} m 柜内配线",
                    "quantity": _round(cable_m, 3),
                    "unit": "m",
                    "unit_price": cable_price,
                    "amount": _round(cable_m * cable_price),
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
                    "amount": _round(row["quantity"] * row["unit_price"]),
                }
            )
        lines.append(_labor_line("CUT", "激光切割", f"轮廓 {cut_m:.2f} m", cut_hours, labor))
        if bend_m > 0:
            lines.append(_labor_line("BEND", "折弯", f"折弯线 {bend_m:.2f} m", bend_hours, labor))
        if weld_m > 0:
            lines.append(
                {
                    "id": "WELD",
                    "label": "焊接",
                    "detail": f"焊缝 {weld_m:.2f} m（焊材与保护气）",
                    "quantity": _round(weld_m, 3),
                    "unit": "m",
                    "unit_price": weld_price,
                    "amount": _round(weld_m * weld_price),
                }
            )
            lines.append(_labor_line("WELD-LABOR", "焊接工时", f"{weld_m:.2f} m，{float(process['weld_speed_m_per_min']):g} m/min", weld_hours, labor))
        if paint_m2 > 0:
            lines.append(
                {
                    "id": "PAINT",
                    "label": "喷涂",
                    "detail": f"{paint_m2:.2f} m²（双面，含前处理）",
                    "quantity": _round(paint_m2, 3),
                    "unit": "m²",
                    "unit_price": paint_price,
                    "amount": _round(paint_m2 * paint_price),
                }
            )
            lines.append(_labor_line("PAINT-LABOR", "喷涂工时", f"{paint_m2:.2f} m²，{float(process['paint_m2_per_hour']):g} m²/h", paint_hours, labor))
        if assembly_hours > 0:
            lines.append(_labor_line("ASSEMBLY", "装配", f"{component_total} 个元件安装位", assembly_hours, labor))
        if wiring_hours > 0:
            lines.append(_labor_line("WIRING", "接线", f"{component_total} 个元件、{holes} 个孔", wiring_hours, labor))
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
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": item.material.thickness,
                "flat_area_m2": _round(item.flat_area_m2, 5),
                "panel_weight_kg": _round(item.panel_weight_kg, 4),
                "total_panel_weight_kg": _round(item.panel_weight_kg * item.quantity, 4),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "bend_length_m": _round(item.bend_length_mm / 1000.0, 3),
                "weld_length_m": _round(item.weld_length_mm / 1000.0, 3),
                "paint_area_m2": _round(item.paint_area_m2, 4),
                "component_count": item.component_count,
                "heat_load_w": _round(item.heat_load_w, 2),
                "busbar_weight_kg": _round(item.busbar.weight_kg, 4),
                "cable_length_m": _round(item.cable.length_m, 3),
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
                "bend": _round(bend_hours, 4),
                "weld": _round(weld_hours, 4),
                "paint": _round(paint_hours, 4),
                "assembly": _round(assembly_hours, 4),
                "wiring": _round(wiring_hours, 4),
                "total": _round(cut_hours + bend_hours + weld_hours + paint_hours + assembly_hours + wiring_hours, 4),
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
