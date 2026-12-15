"""电气成套/配电柜垂直的领域模型：柜体材料、多面板下料、元件、铜排与线缆。

一个成套单件在 ``process`` 里只展开一次：柜体由前门、背板、左右侧板、顶底板与安装板
组成，元件按安装面排布，铜排按截面、长度与相数算出重量、电阻、损耗与温升。排版、
报价、DXF、Word 与校验都读这一份部件与元件数据。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("spcc", "aluzinc", "ss304")
FINISHES = ("powder", "galvanized", "none")

DENSITY = {
    "spcc": 7850.0,
    "aluzinc": 7850.0,
    "ss304": 7930.0,
}

COPPER_DENSITY_KG_MM3 = 8.96e-6
COPPER_RESISTIVITY = 0.0175  # Ω·mm²/m（20 ℃）
HEAT_TRANSFER_W_M2K = 6.0  # 自然对流换热系数

# 品类 → 结构、允许的防护等级、外形特征。structure 决定下料部件与安装面。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "power_cabinet": {"label": "动力配电柜", "structure": "cabinet", "ips": ("IP30", "IP31", "IP54")},
    "lighting_box": {"label": "照明配电箱", "structure": "cabinet", "ips": ("IP30", "IP41", "IP54")},
    "control_cabinet": {"label": "控制柜", "structure": "cabinet", "ips": ("IP54", "IP55")},
    "vfd_cabinet": {"label": "变频柜", "structure": "cabinet", "ips": ("IP21", "IP54")},
    "softstarter_cabinet": {"label": "软启动柜", "structure": "cabinet", "ips": ("IP21", "IP54")},
    "ats_cabinet": {"label": "双电源柜", "structure": "cabinet", "ips": ("IP30", "IP54")},
    "capacitor_cabinet": {"label": "电容补偿柜", "structure": "cabinet", "ips": ("IP21", "IP31")},
    "metering_cabinet": {"label": "计量柜", "structure": "cabinet", "ips": ("IP30", "IP41")},
    "console": {"label": "操作台", "structure": "console", "ips": ("IP30", "IP54")},
    "busway": {"label": "母线槽", "structure": "busway", "ips": ("IP54", "IP65")},
}

# 元件目录：尺寸、发热量与单价都在这里，设计只声明种类与数量。
COMPONENT_SPEC: dict[str, dict[str, Any]] = {
    "breaker": {"label": "断路器", "width": 180.0, "height": 140.0, "depth": 110.0, "heat_w": 12.0, "door": False, "unit_price": 680.0},
    "contactor": {"label": "接触器", "width": 120.0, "height": 120.0, "depth": 110.0, "heat_w": 8.0, "door": False, "unit_price": 320.0},
    "vfd": {"label": "变频器", "width": 220.0, "height": 320.0, "depth": 200.0, "heat_w": 120.0, "door": True, "unit_price": 2600.0},
    "softstarter": {"label": "软启动器", "width": 180.0, "height": 280.0, "depth": 180.0, "heat_w": 90.0, "door": True, "unit_price": 1800.0},
    "ats": {"label": "双电源切换装置", "width": 300.0, "height": 300.0, "depth": 200.0, "heat_w": 60.0, "door": False, "unit_price": 4200.0},
    "meter": {"label": "多功能仪表", "width": 96.0, "height": 96.0, "depth": 80.0, "heat_w": 3.0, "door": True, "unit_price": 260.0},
    "capacitor": {"label": "电力电容器", "width": 150.0, "height": 260.0, "depth": 120.0, "heat_w": 9.0, "door": False, "unit_price": 420.0},
    "terminal": {"label": "端子排", "width": 200.0, "height": 40.0, "depth": 60.0, "heat_w": 2.0, "door": False, "unit_price": 90.0},
    "fan": {"label": "散热风机", "width": 120.0, "height": 120.0, "depth": 38.0, "heat_w": 0.0, "door": False, "unit_price": 150.0},
    "lock": {"label": "门锁", "width": 60.0, "height": 120.0, "depth": 30.0, "heat_w": 0.0, "door": True, "unit_price": 65.0},
}

BUSBAR_SECTIONS: tuple[tuple[float, float], ...] = (
    (20.0, 3.0),
    (30.0, 4.0),
    (40.0, 5.0),
    (50.0, 5.0),
    (60.0, 6.0),
    (80.0, 8.0),
    (100.0, 10.0),
    (120.0, 10.0),
)


class DesignError(ValueError):
    """设计无法分解为可加工的柜体与元件。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    kind: str
    thickness: float
    sheet_length: float
    sheet_width: float
    price_per_m2: float
    density: float
    finish: str

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Material":
        sheet = raw["sheet"]
        kind = str(raw["kind"])
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            kind=kind,
            thickness=float(raw["thickness"]),
            sheet_length=float(sheet["length"]),
            sheet_width=float(sheet["width"]),
            price_per_m2=float(raw["price_per_m2"]),
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 7850.0))),
            finish=str(raw["finish"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "thickness_mm": _round(self.thickness),
            "sheet_length_mm": _round(self.sheet_length),
            "sheet_width_mm": _round(self.sheet_width),
            "price_per_m2": self.price_per_m2,
            "finish": self.finish,
        }


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.thickness <= 0:
            raise DesignError(f"材料 {material.id} 的板厚必须为正")
        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的牌号未知：{material.kind}")
        if material.finish not in FINISHES:
            raise DesignError(f"材料 {material.id} 的表面处理未知：{material.finish}")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一块下料板件。折弯边与焊接边按边向声明，长度由板件尺寸决定。"""

    id: str
    key: str
    role: str
    length: float
    width: float
    bend_sides: tuple[str, ...] = ()
    weld_sides: tuple[str, ...] = ()

    @property
    def area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.length + self.width)

    def side_length(self, side: str) -> float:
        return self.length if side in ("top", "bottom") else self.width

    @property
    def bend_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.bend_sides)

    @property
    def weld_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.weld_sides)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "area_m2": _round(self.area_m2, 6),
            "bend_sides": list(self.bend_sides),
            "weld_sides": list(self.weld_sides),
        }


@dataclass(frozen=True)
class Hole:
    id: str
    part_id: str
    x: float
    y: float
    diameter: float
    kind: str

    @property
    def radius(self) -> float:
        return self.diameter / 2.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "part_id": self.part_id,
            "x_mm": _round(self.x),
            "y_mm": _round(self.y),
            "diameter_mm": _round(self.diameter),
            "kind": self.kind,
        }


@dataclass(frozen=True)
class Component:
    """一个元件实例类型：尺寸与发热量来自元件目录，x/y 是安装面上的左下角。"""

    id: str
    name: str
    kind: str
    quantity: int
    width: float
    height: float
    depth: float
    heat_w: float
    unit_price: float
    mounted_on: str
    x: float = 0.0
    y: float = 0.0

    @property
    def cutout_area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "component_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "depth_mm": _round(self.depth),
            "heat_w": _round(self.heat_w),
            "mounted_on": self.mounted_on,
            "x_mm": _round(self.x),
            "y_mm": _round(self.y),
        }


@dataclass(frozen=True)
class Busbar:
    width: float
    thickness: float
    length: float
    phases: int
    current: float

    @property
    def area_mm2(self) -> float:
        return self.width * self.thickness

    @property
    def weight_kg(self) -> float:
        return self.area_mm2 * self.length * self.phases * COPPER_DENSITY_KG_MM3

    @property
    def resistance_ohm(self) -> float:
        return COPPER_RESISTIVITY * (self.length / 1000.0) / self.area_mm2

    @property
    def loss_w(self) -> float:
        return self.phases * self.current**2 * self.resistance_ohm

    @property
    def surface_m2(self) -> float:
        return 2.0 * (self.width + self.thickness) * self.length * self.phases / 1_000_000.0

    @property
    def temp_rise_k(self) -> float:
        surface = self.surface_m2
        if surface <= 0:
            return 0.0
        return self.loss_w / (HEAT_TRANSFER_W_M2K * surface)

    @property
    def current_density(self) -> float:
        return self.current / self.area_mm2 if self.area_mm2 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "width_mm": _round(self.width),
            "thickness_mm": _round(self.thickness),
            "length_mm": _round(self.length),
            "phases": self.phases,
            "current_a": _round(self.current),
            "area_mm2": _round(self.area_mm2),
            "weight_kg": _round(self.weight_kg, 4),
            "current_density_a_per_mm2": _round(self.current_density, 4),
            "temp_rise_k": _round(self.temp_rise_k, 4),
        }


@dataclass(frozen=True)
class Cable:
    length_m: float
    section_mm2: float
    cores: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "length_m": _round(self.length_m),
            "section_mm2": _round(self.section_mm2),
            "cores": self.cores,
        }


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    structure: str
    material: Material
    quantity: int
    width: float
    height: float
    depth: float
    ip_rating: str
    gasket: bool
    voltage: float
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    components: tuple[Component, ...]
    busbar: Busbar
    cable: Cable
    clearance_mm: float
    creepage_mm: float
    pe_busbar_mm2: float
    support_count: int

    @property
    def thickness(self) -> float:
        return self.material.thickness

    @property
    def finish(self) -> str:
        return self.material.finish

    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts)

    @property
    def panel_weight_kg(self) -> float:
        return self.flat_area_m2 * (self.thickness / 1000.0) * self.material.density

    @property
    def weight_kg(self) -> float:
        return self.panel_weight_kg + self.busbar.weight_kg

    @property
    def bend_length_mm(self) -> float:
        return sum(part.bend_length_mm for part in self.parts)

    @property
    def weld_length_mm(self) -> float:
        return sum(part.weld_length_mm for part in self.parts)

    @property
    def paint_area_m2(self) -> float:
        return 2.0 * self.flat_area_m2 if self.finish == "powder" else 0.0

    @property
    def heat_load_w(self) -> float:
        return sum(component.heat_w * component.quantity for component in self.components)

    @property
    def fan_count(self) -> int:
        return sum(component.quantity for component in self.components if component.kind == "fan")

    @property
    def component_count(self) -> int:
        return sum(component.quantity for component in self.components)

    @property
    def cut_length_mm(self) -> float:
        length = sum(part.perimeter_mm for part in self.parts)
        for component in self.components:
            if component.mounted_on == "door":
                length += 2.0 * (component.width + component.height)
        return length

    @property
    def enclosure_surface_m2(self) -> float:
        w, h, d = self.width / 1000.0, self.height / 1000.0, self.depth / 1000.0
        return 2.0 * (w * h + h * d + w * d)

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "structure": self.structure,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.thickness),
            "finish": self.finish,
            "ip_rating": self.ip_rating,
            "voltage_v": _round(self.voltage),
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "depth_mm": _round(self.depth),
            "flat_area_m2": _round(self.flat_area_m2, 6),
            "panel_weight_kg": _round(self.panel_weight_kg, 4),
            "weight_kg": _round(self.weight_kg, 4),
            "bend_length_mm": _round(self.bend_length_mm),
            "weld_length_mm": _round(self.weld_length_mm),
            "paint_area_m2": _round(self.paint_area_m2, 6),
            "heat_load_w": _round(self.heat_load_w),
            "gasket": self.gasket,
            "clearance_mm": _round(self.clearance_mm),
            "creepage_mm": _round(self.creepage_mm),
            "pe_busbar_mm2": _round(self.pe_busbar_mm2),
            "busbar_support_count": self.support_count,
            "component_count": self.component_count,
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
            "holes": [hole.to_dict() for hole in self.holes],
            "components": [component.to_dict() for component in self.components],
            "busbar": self.busbar.to_dict(),
            "cable": self.cable.to_dict(),
        }


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属板件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def required_supports(length_mm: float, max_spacing_mm: float, min_count: int) -> int:
    """母线支撑数量：按最大支撑间距反算，不少于最小数量。"""
    import math

    span = max(int(math.ceil(length_mm / max_spacing_mm)) + 1, 1)
    return max(span, min_count)


def ip_digit(ip: str) -> str:
    """取 IP 等级的第一位特征数字字符（IP54 → '5'）。"""
    return ip[2] if len(ip) >= 3 else "0"
