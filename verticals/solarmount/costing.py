"""光伏支架成本模型：钢材/铝材按重量、镀锌按面积、连接件按套、混凝土按体积，工序按工时。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.solarmount@1.0.0"


def _round(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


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


class SolarMountCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        steel_price = float(pricing["steel_per_kg"])
        aluminum_price = float(pricing["aluminum_per_kg"])
        connector_price = float(pricing["connector_per_set"])
        concrete_price = float(pricing["concrete_per_m3"])
        galvanize_price = float(pricing["galvanize_per_m2"])
        weld_price = float(pricing["weld_per_m"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in {item.material.id: item.material for item in items}.values():
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            row_area = sum(item.plate_area_m2 * item.quantity for item in items if item.material.id == material.id)
            area = sheets * material.sheet_area_m2
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "thickness_mm": _round(material.thickness),
                    "finish": material.finish,
                    "sheets": sheets,
                    "sheet_length_mm": _round(material.sheet_length, 1),
                    "sheet_width_mm": _round(material.sheet_width, 1),
                    "sheet_area_m2": _round(material.sheet_area_m2, 4),
                    "sheet_weight_kg": _round(material.sheet_weight_kg, 3),
                    "area_m2": _round(area, 4),
                    "weight_kg": _round(area * (material.thickness / 1000.0) * material.density, 3),
                    "price_per_kg": material.price_per_kg,
                    "amount": _round(row_area * (material.thickness / 1000.0) * material.density * material.price_per_kg),
                }
            )

        steel_kg = sum(item.steel_weight_kg * item.quantity for item in items)
        aluminum_kg = sum(item.aluminum_weight_kg * item.quantity for item in items)
        galvanized_area = sum(item.galvanized_area_m2 * item.quantity for item in items)
        bolt_sets = sum(item.bolt_count * item.quantity for item in items)
        concrete_m3 = sum(item.concrete_volume_m3 * item.quantity for item in items)
        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        bend_m = sum(item.bend_length_mm * item.quantity for item in items) / 1000.0
        weld_m = sum(item.weld_length_mm * item.quantity for item in items) / 1000.0
        unit_count = sum(item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        punch_hours = bolt_sets / float(process["punch_holes_per_min"]) / 60.0
        bend_hours = bend_m / float(process["bend_speed_m_per_min"]) / 60.0
        weld_hours = weld_m / float(process["weld_speed_m_per_min"]) / 60.0
        galvanize_hours = galvanized_area / float(process["galvanize_m2_per_hour"])
        assembly_hours = unit_count * float(process["assembly_minutes_per_unit"]) / 60.0
        foundation_hours = concrete_m3 * float(process["foundation_minutes_per_m3"]) / 60.0

        lines: list[dict[str, Any]] = []
        if steel_kg > 0:
            lines.append(
                {
                    "id": "STEEL",
                    "label": "钢构件与钢板",
                    "detail": f"{steel_kg:.2f} kg（Q235/Q355，按体积 × 7850 kg/m³）",
                    "quantity": _round(steel_kg, 3),
                    "unit": "kg",
                    "unit_price": steel_price,
                    "amount": _round(steel_kg * steel_price),
                }
            )
        if aluminum_kg > 0:
            lines.append(
                {
                    "id": "ALUMINUM",
                    "label": "铝型材",
                    "detail": f"{aluminum_kg:.2f} kg（6063-T5，按体积 × 2700 kg/m³）",
                    "quantity": _round(aluminum_kg, 3),
                    "unit": "kg",
                    "unit_price": aluminum_price,
                    "amount": _round(aluminum_kg * aluminum_price),
                }
            )
        if galvanized_area > 0:
            lines.append(
                {
                    "id": "GALVANIZE",
                    "label": "热浸锌",
                    "detail": f"{galvanized_area:.2f} m²（构件表面积累加，含型钢内外表面）",
                    "quantity": _round(galvanized_area, 3),
                    "unit": "m²",
                    "unit_price": galvanize_price,
                    "amount": _round(galvanized_area * galvanize_price),
                }
            )
        if bolt_sets > 0:
            diameters = sorted({f"M{item.bolt_diameter:g}" for item in items})
            lines.append(
                {
                    "id": "CONNECTOR",
                    "label": "连接件",
                    "detail": f"{bolt_sets} 套（{'/'.join(diameters)} 螺栓、螺母与垫圈）",
                    "quantity": bolt_sets,
                    "unit": "套",
                    "unit_price": connector_price,
                    "amount": _round(bolt_sets * connector_price),
                }
            )
        if concrete_m3 > 0:
            lines.append(
                {
                    "id": "CONCRETE",
                    "label": "混凝土基础",
                    "detail": f"{concrete_m3:.3f} m³（C25 及以上，按抗倾覆反算）",
                    "quantity": _round(concrete_m3, 3),
                    "unit": "m³",
                    "unit_price": concrete_price,
                    "amount": _round(concrete_m3 * concrete_price),
                }
            )
        lines.append(_labor_line("CUT", "切割下料", f"轮廓与型材 {cut_m:.2f} m", cut_hours, labor))
        if punch_hours > 0:
            lines.append(_labor_line("PUNCH", "冲孔", f"{bolt_sets} 个螺栓孔", punch_hours, labor))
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
            lines.append(_labor_line("WELD-LABOR", "焊接工时", f"{weld_m:.2f} m", weld_hours, labor))
        if galvanize_hours > 0:
            lines.append(_labor_line("GALV-LABOR", "镀锌工时", f"{galvanized_area:.2f} m²", galvanize_hours, labor))
        if foundation_hours > 0:
            lines.append(_labor_line("FOUNDATION", "基础施工", f"{concrete_m3:.3f} m³", foundation_hours, labor))
        if assembly_hours > 0:
            lines.append(_labor_line("ASSEMBLY", "组装", f"{unit_count} 套支架", assembly_hours, labor))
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
                "material_id": item.material.id,
                "kind": item.material.kind,
                "thickness_mm": _round(item.material.thickness),
                "span_mm": _round(item.span),
                "height_mm": _round(item.height),
                "plate_weight_kg": _round(item.plate_weight_kg, 4),
                "profile_weight_kg": _round(item.profile_weight_kg, 4),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "galvanized_area_m2": _round(item.galvanized_area_m2, 4),
                "bolt_count": item.bolt_count,
                "concrete_volume_m3": _round(item.concrete_volume_m3, 4),
                "part_count": len(item.parts),
            }
            for item in items
        ]

        hours = {
            "cut": _round(cut_hours, 4),
            "punch": _round(punch_hours, 4),
            "bend": _round(bend_hours, 4),
            "weld": _round(weld_hours, 4),
            "galvanize": _round(galvanize_hours, 4),
            "assembly": _round(assembly_hours, 4),
            "foundation": _round(foundation_hours, 4),
        }
        hours["total"] = _round(sum(hours.values()), 4)

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "items": item_rows,
            "lines": lines,
            "process_hours": hours,
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "steel_per_kg": steel_price,
                "aluminum_per_kg": aluminum_price,
                "connector_per_set": connector_price,
                "concrete_per_m3": concrete_price,
                "galvanize_per_m2": galvanize_price,
                "weld_per_m": weld_price,
                "labor_rate_per_hour": labor,
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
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
