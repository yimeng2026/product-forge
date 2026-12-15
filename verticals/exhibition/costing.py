"""展陈/展台成本模型：板材与亚克力按整板面积、铝型材按米、喷绘按面积、LED 按颗，
五金连接件按件，开料/CNC/组装/喷绘/灯光按工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import SHEET_KINDS, Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.exhibition@1.0.0"

MATERIAL_LABEL = {
    "wood_board": "板材",
    "aluminum": "铝型材",
    "acrylic": "亚克力",
    "fabric": "喷绘布",
    "led": "LED 模组",
}


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


class ExhibitionCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        connector_price = float(pricing["connector_per_piece"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        totals: dict[str, dict[str, Any]] = {}
        for item in items:
            for usage in item.usages:
                row = totals.setdefault(usage.material.id, {"material": usage.material, "quantity": 0.0})
                row["quantity"] += usage.quantity * item.quantity
                row["detail"] = usage.detail

        materials: list[dict[str, Any]] = []
        for material_id in sorted(totals):
            material = totals[material_id]["material"]
            measured = totals[material_id]["quantity"]
            sheets = counts.get(material_id, 0)
            if material.kind in SHEET_KINDS and sheets > 0:
                quantity = sheets * material.sheet_area_m2
                quantity = _round(quantity, 4)
                amount = _round(quantity * material.price_per_unit)
                materials.append(
                    {
                        "material_id": material.id,
                        "name": material.name,
                        "kind": material.kind,
                        "unit": material.unit,
                        "quantity": quantity,
                        "unit_price": material.price_per_unit,
                        "amount": amount,
                        "sheets": sheets,
                    }
                )
            else:
                quantity = _round(measured, 4)
                materials.append(
                    {
                        "material_id": material.id,
                        "name": material.name,
                        "kind": material.kind,
                        "unit": material.unit,
                        "quantity": quantity,
                        "unit_price": material.price_per_unit,
                        "amount": _round(quantity * material.price_per_unit),
                    }
                )

        connectors = sum(item.connector_count * item.quantity for item in items)
        cut_length_m = sum(part.perimeter_mm * item.quantity for item in items for part in item.parts) / 1000.0
        holes = sum(len(item.holes) * item.quantity for item in items)
        panel_area = sum(item.flat_area_m2 * item.quantity for item in items)
        print_area = sum(item.print_area_m2 * item.quantity for item in items)
        led_total = sum(item.led_count * item.quantity for item in items)

        cut_hours = cut_length_m / float(process["cut_speed_m_per_min"]) / 60.0
        cnc_hours = holes * float(process["cnc_minutes_per_hole"]) / 60.0
        assembly_hours = panel_area * float(process["assembly_minutes_per_m2"]) / 60.0
        print_hours = print_area / float(process["print_m2_per_hour"])
        light_hours = led_total * float(process["light_minutes_per_led"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            detail = f"{row['quantity']:g} {row['unit']}"
            if "sheets" in row:
                detail += f"（{row['sheets']} 张整板）"
            lines.append(
                {
                    "id": f"MATERIAL-{row['kind'].upper()}",
                    "label": f"{MATERIAL_LABEL.get(row['kind'], '材料')} {row['name']}",
                    "detail": detail,
                    "quantity": row["quantity"],
                    "unit": row["unit"],
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        lines.append(
            {
                "id": "HARDWARE",
                "label": "五金连接件与角件",
                "detail": f"{connectors} 件（每 1.2 m 型材一个连接件 + 角件）",
                "quantity": connectors,
                "unit": "件",
                "unit_price": connector_price,
                "amount": _round(connectors * connector_price),
            }
        )
        lines.append(_labor_line("CUT", "开料", f"板件轮廓 {cut_length_m:.2f} m", cut_hours, labor))
        lines.append(_labor_line("CNC", "CNC 开孔", f"{holes} 个连接孔/散热孔/螺栓孔", cnc_hours, labor))
        lines.append(_labor_line("ASSEMBLY", "组装", f"面材 {panel_area:.2f} m²", assembly_hours, labor))
        if print_area > 0:
            lines.append(_labor_line("PRINT", "喷绘", f"{print_area:.2f} m²", print_hours, labor))
        if led_total > 0:
            lines.append(_labor_line("LIGHT", "灯光安装", f"{led_total} 颗 LED 模组", light_hours, labor))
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
                "width_mm": _round(item.width, 1),
                "height_mm": _round(item.height, 1),
                "depth_mm": _round(item.depth, 1),
                "frame_series": item.frame_series,
                "wood_area_m2": _round(item.wood_area_m2, 5),
                "aluminum_length_m": _round(item.aluminum_length_m, 4),
                "acrylic_area_m2": _round(item.acrylic_area_m2, 5),
                "print_area_m2": _round(item.print_area_m2, 5),
                "led_count": item.led_count,
                "connector_count": item.connector_count,
                "module_count": item.module_count,
                "self_weight_kg": _round(item.self_weight_kg, 4),
                "total_weight_kg": _round(item.total_weight_kg, 4),
                "power_w": _round(item.power_w, 3),
                "deflection_mm": _round(item.deflection_mm, 4),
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
                "assembly": _round(assembly_hours, 4),
                "print": _round(print_hours, 4),
                "light": _round(light_hours, 4),
                "total": _round(cut_hours + cnc_hours + assembly_hours + print_hours + light_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "connector_per_piece": connector_price,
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
        "| 项目 | 说明 | 数量 | 单位 | 单价 | 金额 |",
        "| --- | --- | ---: | --- | ---: | ---: |",
    ]
    for line in quote["lines"]:
        lines.append(
            f"| {line['label']} | {line['detail']} | {line['quantity']:g} | {line['unit']} | "
            f"{line['unit_price']:,.2f} | {line['amount']:,.2f} |"
        )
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
