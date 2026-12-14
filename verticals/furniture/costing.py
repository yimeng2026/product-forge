"""用料与报价。

用料来自排版几何（每张板材的面积分解），报价由板材、封边、五金、加工与组装
逐项构成。金额一律用 Decimal 运算并四舍五入到分，保证明细与合计逐项对得上。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Mapping, Sequence

from core.geometry import NestResult, SheetLayout, sheet_area_breakdown

from .model import MILLION, Hardware, Material, Panel, load_bands, load_hardware, load_materials

QUOTE_CONTRACT = "quote.furniture@1.0.0"
CENT = Decimal("0.01")
MILLI = Decimal("0.001")

CONNECTORS_PER_FIXED_PANEL = 4
PINS_PER_SHELF = 4
LEGS_PER_CABINET = 4


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class QuoteLine:
    category: str
    item_id: str
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    amount: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "item_id": self.item_id,
            "description": self.description,
            "quantity": float(self.quantity),
            "unit": self.unit,
            "unit_price": float(self.unit_price),
            "amount": float(self.amount),
        }


@dataclass(frozen=True)
class MaterialUsage:
    material_id: str
    material_name: str
    thickness_mm: float
    sheets: int
    sheet_length_mm: float
    sheet_width_mm: float
    sheet_area: Decimal  # mm²
    parts_area: Decimal
    kerf_area: Decimal
    trim_area: Decimal
    offcut_area: Decimal

    @property
    def utilization(self) -> Decimal:
        return self.parts_area / self.sheet_area

    def to_dict(self) -> dict[str, Any]:
        def m2(area: Decimal) -> float:
            return round(float(area / MILLION), 6)

        return {
            "material_id": self.material_id,
            "material_name": self.material_name,
            "thickness_mm": self.thickness_mm,
            "sheets": self.sheets,
            "sheet_length_mm": self.sheet_length_mm,
            "sheet_width_mm": self.sheet_width_mm,
            "sheet_area_m2": m2(self.sheet_area),
            "parts_area_m2": m2(self.parts_area),
            "kerf_area_m2": m2(self.kerf_area),
            "trim_area_m2": m2(self.trim_area),
            "offcut_area_m2": m2(self.offcut_area),
            "utilization": round(float(self.utilization), 6),
        }


@dataclass(frozen=True)
class Quote:
    project: str
    currency: str
    usage: tuple[MaterialUsage, ...]
    lines: tuple[QuoteLine, ...]
    totals: Mapping[str, Decimal]
    rates: Mapping[str, Decimal]
    missing_hardware: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract": QUOTE_CONTRACT,
            "project": self.project,
            "currency": self.currency,
            "usage": [item.to_dict() for item in self.usage],
            "lines": [line.to_dict() for line in self.lines],
            "totals": {key: float(value) for key, value in self.totals.items()},
            "rates": {key: float(value) for key, value in self.rates.items()},
            "missing_hardware": list(self.missing_hardware),
        }


def material_usage(nesting: NestResult, materials: Mapping[str, Material]) -> list[MaterialUsage]:
    """按板材汇总用料：每张板材的面积分解之和。"""
    grouped: dict[str, list[SheetLayout]] = defaultdict(list)
    for layout in nesting.sheets:
        grouped[layout.spec.material].append(layout)
    usage = []
    for material_id in sorted(grouped):
        layouts = grouped[material_id]
        areas = [sheet_area_breakdown(layout, nesting.kerf, nesting.trim) for layout in layouts]
        material = materials[material_id]

        def total(attribute: str) -> Decimal:
            return sum((getattr(area, attribute) for area in areas), Decimal(0))

        usage.append(
            MaterialUsage(
                material_id=material_id,
                material_name=material.name,
                thickness_mm=material.thickness,
                sheets=len(layouts),
                sheet_length_mm=material.sheet_length,
                sheet_width_mm=material.sheet_width,
                sheet_area=total("sheet"),
                parts_area=total("parts"),
                kerf_area=total("kerf"),
                trim_area=total("trim"),
                offcut_area=total("offcut"),
            )
        )
    return usage


def hardware_quantities(panels: Sequence[Panel], by_role: Mapping[str, Hardware]) -> tuple[dict[str, int], list[str]]:
    """由板件推出五金用量；返回（按五金 id 的用量, 缺少报价的用途）。"""
    doors = [panel for panel in panels if panel.role == "door"]
    drawer_fronts = [panel for panel in panels if panel.role == "drawer_front"]
    needed = {
        "hinge": sum(sum(1 for hole in panel.holes if hole.purpose == "hinge_cup") * panel.qty for panel in doors),
        "slide": len(drawer_fronts),
        "shelf_pin": PINS_PER_SHELF * sum(panel.qty for panel in panels if panel.role == "shelf"),
        "connector": CONNECTORS_PER_FIXED_PANEL * sum(panel.qty for panel in panels if panel.role in ("top", "bottom")),
        "leg": LEGS_PER_CABINET * sum(panel.qty for panel in panels if panel.role == "plinth"),
        "handle": len(doors) + len(drawer_fronts),
    }
    quantities: dict[str, int] = {}
    missing: list[str] = []
    for role, quantity in needed.items():
        if quantity == 0:
            continue
        item = by_role.get(role)
        if item is None:
            if role != "handle":  # 拉手是可选五金
                missing.append(role)
            continue
        quantities[item.id] = quantity
    return quantities, sorted(missing)


class FurnitureCostModel:
    """实现 core.geometry.CostModel。"""

    def cost(self, design: Mapping[str, Any], panels: Sequence[Panel], nesting: NestResult) -> Quote:
        materials = load_materials(design)
        bands = load_bands(design)
        hardware = load_hardware(design)
        by_role = {item.role: item for item in hardware.values()}
        pricing = design["pricing"]
        waste_rate = Decimal(str(design["edge_banding"].get("waste_rate", 0)))

        def line(category: str, item_id: str, description: str, quantity: Decimal, unit: str, unit_price: Decimal) -> QuoteLine:
            return QuoteLine(
                category=category,
                item_id=item_id,
                description=description,
                quantity=quantity,
                unit=unit,
                unit_price=unit_price,
                amount=money(quantity * unit_price),
            )

        lines: list[QuoteLine] = []
        usage = material_usage(nesting, materials)
        for item in usage:
            lines.append(
                line("material", item.material_id, f"{item.material_name} × {item.sheets} 张", Decimal(item.sheets), "张", materials[item.material_id].price_per_sheet)
            )

        band_lengths: dict[str, Decimal] = defaultdict(Decimal)
        for panel in panels:
            for band_id, meters in panel.band_length_by_id().items():
                band_lengths[band_id] += meters
        for band_id in sorted(band_lengths):
            billed = (band_lengths[band_id] * (Decimal(1) + waste_rate)).quantize(MILLI, rounding=ROUND_HALF_UP)
            lines.append(
                line("edge_band", band_id, f"{bands[band_id].name} × {billed} m（含损耗）", billed, "m", bands[band_id].price_per_m)
            )

        quantities, missing = hardware_quantities(panels, by_role)
        for hardware_id in sorted(quantities):
            item = hardware[hardware_id]
            lines.append(line("hardware", hardware_id, item.name, Decimal(quantities[hardware_id]), item.unit, item.unit_price))

        part_count = sum(panel.qty for panel in panels)
        hole_count = sum(len(panel.holes) * panel.qty for panel in panels)
        net_band_m = sum(band_lengths.values(), Decimal(0)).quantize(MILLI, rounding=ROUND_HALF_UP)
        cabinet_count = len(design["cabinets"])
        lines.append(line("machining", "cutting", f"开料 {part_count} 件", Decimal(part_count), "件", Decimal(str(pricing["cutting_per_part"]))))
        lines.append(line("machining", "drilling", f"开孔 {hole_count} 孔", Decimal(hole_count), "孔", Decimal(str(pricing["drilling_per_hole"]))))
        lines.append(line("machining", "banding", f"封边加工 {net_band_m} m", net_band_m, "m", Decimal(str(pricing["banding_per_m"]))))
        lines.append(line("assembly", "assembly", f"组装 {cabinet_count} 个柜体", Decimal(cabinet_count), "个", Decimal(str(pricing["assembly_per_cabinet"]))))

        subtotal = sum((item.amount for item in lines), Decimal(0))
        overhead = money(subtotal * Decimal(str(pricing["overhead_rate"])))
        cost_total = subtotal + overhead
        margin = money(cost_total * Decimal(str(pricing["margin_rate"])))
        price_excl_tax = cost_total + margin
        tax = money(price_excl_tax * Decimal(str(pricing["tax_rate"])))
        totals = {
            "cost_subtotal": subtotal,
            "overhead": overhead,
            "cost_total": cost_total,
            "margin": margin,
            "price_excl_tax": price_excl_tax,
            "tax": tax,
            "total": price_excl_tax + tax,
        }
        rates = {
            "overhead_rate": Decimal(str(pricing["overhead_rate"])),
            "margin_rate": Decimal(str(pricing["margin_rate"])),
            "tax_rate": Decimal(str(pricing["tax_rate"])),
            "band_waste_rate": waste_rate,
        }
        return Quote(
            project=design["project"]["name"],
            currency=pricing["currency"],
            usage=tuple(usage),
            lines=tuple(lines),
            totals=totals,
            rates=rates,
            missing_hardware=tuple(missing),
        )
