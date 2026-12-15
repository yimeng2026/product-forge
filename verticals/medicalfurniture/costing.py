"""医疗家具成本模型：板材面积、不锈钢面积与重量、人造石面积、铝型材米数、五金与工序工时。

板材与人造石按面积计价，304 不锈钢按重量计价（面积与重量同时列出），铝型材按米，
封边条与焊缝按米，铰链/滑轨/拉手/脚踏/龙头按件；开料、封边、CNC、折弯、焊接、组装按工时。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import Item, Material
from .nesting import sheet_counts

QUOTE_CONTRACT = "quote.medicalfurniture@1.0.0"

HARDWARE_LABEL = {
    "hinge": "铰链",
    "slide": "滑轨",
    "handle": "拉手",
    "pedal": "脚踏",
    "faucet": "龙头",
}
HARDWARE_PRICE_KEY = {
    "hinge": "hinge_price",
    "slide": "slide_price",
    "handle": "handle_price",
    "pedal": "pedal_price",
    "faucet": "faucet_price",
}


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


class MedicalFurnitureCostModel:
    def cost(self, design: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> dict[str, Any]:
        process = design["process"]
        pricing = design["pricing"]
        labor = float(pricing["labor_rate_per_hour"])
        steel_price = float(pricing["ss304_per_kg"])
        edge_band_price = float(pricing["edge_band_per_m"])
        weld_price = float(pricing["weld_per_m"])
        setup_price = float(pricing["setup_per_item"])

        counts = sheet_counts(nesting)
        materials: list[dict[str, Any]] = []
        for material in self._sheet_materials(items):
            sheets = counts.get(material.id, 0)
            if sheets == 0:
                continue
            area = sheets * material.sheet_area_m2
            weight = area * (material.thickness / 1000.0) * material.density
            if material.kind == "ss304":
                unit, billing, unit_price = "kg", weight, steel_price
            else:
                unit, billing, unit_price = "m²", area, material.price_per_m2
            materials.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "thickness_mm": material.thickness,
                    "finish": material.finish,
                    "fire_rating": material.fire_rating,
                    "sheets": sheets,
                    "sheet_length_mm": _round(material.sheet_length, 1),
                    "sheet_width_mm": _round(material.sheet_width, 1),
                    "sheet_area_m2": _round(material.sheet_area_m2, 4),
                    "sheet_weight_kg": _round(material.sheet_weight_kg, 3),
                    "area_m2": _round(area, 4),
                    "weight_kg": _round(weight, 3),
                    "price_per_m2": material.price_per_m2,
                    "pricing_unit": unit,
                    "billing_quantity": _round(billing, 4),
                    "unit_price": unit_price,
                    "amount": _round(billing * unit_price),
                }
            )

        auxiliary: list[dict[str, Any]] = []
        for material in self._aux_materials(items):
            length = sum(item.aluminum_length_m * item.quantity for item in items if self._uses(item, material.id))
            if length <= 0:
                continue
            auxiliary.append(
                {
                    "material_id": material.id,
                    "name": material.name,
                    "kind": material.kind,
                    "quantity": _round(length, 4),
                    "unit": "m",
                    "unit_price": material.price_per_m,
                    "amount": _round(length * material.price_per_m),
                }
            )

        hardware_counts: dict[str, int] = {}
        for item in items:
            for kind, count in item.hardware.items():
                hardware_counts[kind] = hardware_counts.get(kind, 0) + count * item.quantity
        hardware: list[dict[str, Any]] = []
        for kind, count in sorted(hardware_counts.items()):
            if count <= 0:
                continue
            price = float(pricing[HARDWARE_PRICE_KEY[kind]])
            hardware.append(
                {
                    "kind": kind,
                    "name": HARDWARE_LABEL[kind],
                    "quantity": count,
                    "unit_price": price,
                    "amount": _round(count * price),
                }
            )

        cut_m = sum(item.cut_length_mm * item.quantity for item in items) / 1000.0
        edge_band_m = sum(item.edge_band_length_mm * item.quantity for item in items) / 1000.0
        bend_m = sum(item.bend_length_mm * item.quantity for item in items) / 1000.0
        weld_m = sum(item.weld_length_mm * item.quantity for item in items) / 1000.0
        holes = sum(item.hole_count * item.quantity for item in items)
        parts_count = sum(len(item.parts) * item.quantity for item in items)

        cut_hours = cut_m / float(process["cut_speed_m_per_min"]) / 60.0
        edge_band_hours = edge_band_m / float(process["edge_band_speed_m_per_min"]) / 60.0
        cnc_hours = holes * float(process["cnc_seconds_per_hole"]) / 3600.0
        bend_hours = bend_m / float(process["bend_speed_m_per_min"]) / 60.0
        weld_hours = weld_m / float(process["weld_speed_m_per_min"]) / 60.0
        assembly_hours = parts_count * float(process["assembly_minutes_per_part"]) / 60.0

        lines: list[dict[str, Any]] = []
        for row in materials:
            lines.append(
                {
                    "id": f"MATERIAL-{row['material_id']}",
                    "label": f"{'不锈钢' if row['kind'] == 'ss304' else '人造石' if row['kind'] == 'solid_surface' else '板材'} {row['name']}",
                    "detail": (
                        f"{row['kind']} {row['thickness_mm']:g} mm，{row['sheets']} 张板，"
                        f"按{row['pricing_unit']}计价"
                    ),
                    "quantity": row["billing_quantity"],
                    "unit": row["pricing_unit"],
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        for row in auxiliary:
            lines.append(
                {
                    "id": f"AUX-{row['material_id']}",
                    "label": f"铝型材 {row['name']}",
                    "detail": f"{row['quantity']:.2f} m",
                    "quantity": row["quantity"],
                    "unit": row["unit"],
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        for row in hardware:
            lines.append(
                {
                    "id": f"HARDWARE-{row['kind'].upper()}",
                    "label": f"五金 {row['name']}",
                    "detail": f"{row['quantity']} 件",
                    "quantity": row["quantity"],
                    "unit": "件",
                    "unit_price": row["unit_price"],
                    "amount": row["amount"],
                }
            )
        if edge_band_m > 0:
            lines.append(
                {
                    "id": "EDGE-BAND-MATERIAL",
                    "label": "封边条",
                    "detail": f"{edge_band_m:.2f} m（{float(process['edge_band_thickness_mm']):g} mm 厚）",
                    "quantity": _round(edge_band_m, 3),
                    "unit": "m",
                    "unit_price": edge_band_price,
                    "amount": _round(edge_band_m * edge_band_price),
                }
            )
        lines.append(_labor_line("CUT", "开料", f"锯切轮廓 {cut_m:.2f} m", cut_hours, labor))
        if edge_band_m > 0:
            lines.append(_labor_line("EDGE-BAND", "封边", f"封边条 {edge_band_m:.2f} m", edge_band_hours, labor))
        if holes > 0:
            lines.append(_labor_line("CNC", "CNC 钻孔", f"{holes} 个孔，{float(process['cnc_seconds_per_hole']):g} s/孔", cnc_hours, labor))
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
            lines.append(
                _labor_line(
                    "WELD-LABOR",
                    "焊接工时",
                    f"{weld_m:.2f} m，{float(process['weld_speed_m_per_min']):g} m/min",
                    weld_hours,
                    labor,
                )
            )
        lines.append(_labor_line("ASSEMBLY", "组装", f"{parts_count} 块部件、{holes} 个孔位", assembly_hours, labor))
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

        item_rows = []
        for item in items:
            row: dict[str, Any] = {
                "item_id": item.id,
                "name": item.name,
                "category": item.category,
                "structure": item.structure,
                "quantity": item.quantity,
                "body_material_id": item.body.id,
                "board_area_m2": _round(item.board_area_m2, 4),
                "steel_area_m2": _round(item.steel_area_m2, 4),
                "steel_weight_kg": _round(item.steel_weight_kg, 4),
                "stone_area_m2": _round(item.stone_area_m2, 4),
                "aluminum_length_m": _round(item.aluminum_length_m, 4),
                "weight_kg": _round(item.weight_kg, 4),
                "total_weight_kg": _round(item.weight_kg * item.quantity, 4),
                "part_count": len(item.parts),
                "hole_count": item.hole_count,
                "shelf_count": item.shelf_count,
                "shelf_capacity_kg": _round(item.shelf_capacity_kg),
                "cabinet_capacity_kg": _round(item.cabinet_capacity_kg),
                "worktop_capacity_kg_m2": _round(item.worktop_capacity_kg_m2),
                "hinge_count": item.hardware["hinge"],
                "slide_count": item.hardware["slide"],
                "handle_count": item.hardware["handle"],
                "pedal_count": item.hardware["pedal"],
                "faucet_count": item.hardware["faucet"],
                "door_height_mm": _round(item.door_height_mm),
                "corner_radius_mm": _round(item.corner_radius),
                "edge_band_length_m": _round(item.edge_band_length_mm / 1000.0, 3),
                "bend_length_m": _round(item.bend_length_mm / 1000.0, 3),
                "weld_length_m": _round(item.weld_length_mm / 1000.0, 3),
            }
            if item.worktop is not None:
                row["worktop_material_id"] = item.worktop.id
            item_rows.append(row)

        return {
            "contract": QUOTE_CONTRACT,
            "project": design["project"]["name"],
            "currency": pricing["currency"],
            "materials": materials,
            "auxiliary": auxiliary,
            "hardware": hardware,
            "items": item_rows,
            "lines": lines,
            "process_hours": {
                "cut": _round(cut_hours, 4),
                "edge_band": _round(edge_band_hours, 4),
                "cnc": _round(cnc_hours, 4),
                "bend": _round(bend_hours, 4),
                "weld": _round(weld_hours, 4),
                "assembly": _round(assembly_hours, 4),
                "total": _round(cut_hours + edge_band_hours + cnc_hours + bend_hours + weld_hours + assembly_hours, 4),
            },
            "direct_cost": direct,
            "overhead": overhead,
            "margin": margin,
            "tax": tax,
            "total": total,
            "rates": {
                "labor_rate_per_hour": labor,
                "ss304_per_kg": steel_price,
                "edge_band_per_m": edge_band_price,
                "weld_per_m": weld_price,
                "hinge_price": float(pricing["hinge_price"]),
                "slide_price": float(pricing["slide_price"]),
                "handle_price": float(pricing["handle_price"]),
                "pedal_price": float(pricing["pedal_price"]),
                "faucet_price": float(pricing["faucet_price"]),
                "setup_per_item": setup_price,
                "overhead_rate": float(pricing["overhead_rate"]),
                "margin_rate": float(pricing["margin_rate"]),
                "tax_rate": float(pricing["tax_rate"]),
            },
        }

    @staticmethod
    def _sheet_materials(items: Sequence[Item]) -> list[Material]:
        seen: dict[str, Material] = {}
        for item in items:
            for material in item.materials:
                if material.sheeted:
                    seen.setdefault(material.id, material)
        return list(seen.values())

    @staticmethod
    def _aux_materials(items: Sequence[Item]) -> list[Material]:
        seen: dict[str, Material] = {}
        for item in items:
            for material in item.materials:
                if material.kind == "aluminum":
                    seen.setdefault(material.id, material)
        return list(seen.values())

    @staticmethod
    def _uses(item: Item, material_id: str) -> bool:
        return any(material.id == material_id for material in item.materials)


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
        lines.append(
            f"| {line['label']} | {line['quantity']:g} | {line['unit']} | {line['unit_price']:,.2f} | {line['amount']:,.2f} |"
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
