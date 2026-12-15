"""木门/定制门垂直的领域模型：材料、门板部件、封边、五金孔、玻璃、芯材与百叶。

门扇与门套的尺寸只在 ``process`` 里计算一次：一个单件由若干下料部件（Part）组成，
门套是三根型材（两根立梃 + 一根上槛），其余品类是一块门板。排版、报价、DXF、Word
与校验都读这一份部件数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("solid_wood", "plywood", "mdf", "veneer", "fireboard")
EDGE_SIDES = ("left", "right", "top", "bottom")
GLASS_DENSITY = 2500.0

DENSITY = {
    "solid_wood": 700.0,
    "plywood": 620.0,
    "mdf": 750.0,
    "veneer": 700.0,
    "fireboard": 900.0,
}

# 品类 → 门板类别与结构特征。class 决定门厚窗口，其余决定五金/芯材/玻璃/百叶。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "swing_door": {"label": "平开门", "class": "leaf", "hinged": True, "lock": True},
    "sliding_door": {"label": "推拉门", "class": "leaf", "roller": True},
    "folding_door": {"label": "折叠门", "class": "leaf", "hinged": True, "double_hinge": True},
    "fire_door": {"label": "防火门", "class": "leaf", "hinged": True, "lock": True, "core": True},
    "entry_door": {"label": "入户门", "class": "leaf", "hinged": True, "lock": True},
    "cabinet_door": {"label": "橱柜门", "class": "cabinet", "hinged": True},
    "wardrobe_door": {"label": "衣柜门", "class": "cabinet", "roller": True},
    "louver_door": {"label": "百叶门", "class": "leaf", "hinged": True, "louver": True},
    "glass_door": {"label": "玻璃门", "class": "leaf", "hinged": True, "glass": True},
    "door_frame": {"label": "门套", "class": "frame", "multi_part": True},
}

CLASS_THICKNESS = {
    "leaf": (35.0, 40.0, 45.0),
    "cabinet": (18.0, 20.0),
    "frame": (18.0, 20.0, 22.0, 25.0),
}

# 门套立梃/上槛按洞口尺寸 + 两根边梃的搭接量下料。
FRAME_OVERLAP_MM = 0.0


class DesignError(ValueError):
    """设计无法分解为可加工的门件。"""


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
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 700.0))),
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
        }


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.thickness <= 0:
            raise DesignError(f"材料 {material.id} 的板厚必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一块下料部件。门板是一块，门套是两根立梃加一根上槛。"""

    id: str
    key: str
    role: str
    length: float
    width: float

    @property
    def area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.length + self.width)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "area_m2": _round(self.area_m2, 6),
        }


@dataclass(frozen=True)
class Edge:
    part_id: str
    side: str
    length: float

    def to_dict(self) -> dict[str, Any]:
        return {"part_id": self.part_id, "side": self.side, "length_mm": _round(self.length)}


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
class Glass:
    thickness: float
    width: float
    height: float

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    @property
    def weight_kg(self) -> float:
        return self.area_m2 * (self.thickness / 1000.0) * GLASS_DENSITY

    def to_dict(self) -> dict[str, Any]:
        return {
            "thickness_mm": _round(self.thickness),
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "area_m2": _round(self.area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
        }


@dataclass(frozen=True)
class Core:
    kind: str
    thickness: float
    density: float
    area_m2: float

    @property
    def weight_kg(self) -> float:
        return self.area_m2 * (self.thickness / 1000.0) * self.density

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "thickness_mm": _round(self.thickness),
            "density_kg_m3": _round(self.density, 1),
            "area_m2": _round(self.area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
        }


@dataclass(frozen=True)
class Louver:
    slat_count: int
    slot_width: float
    slot_pitch: float
    slot_length: float

    @property
    def span_mm(self) -> float:
        return (self.slat_count - 1) * self.slot_pitch + self.slot_width

    @property
    def slot_perimeter_mm(self) -> float:
        return 2 * (self.slot_length + self.slot_width)

    def to_dict(self) -> dict[str, Any]:
        return {
            "slat_count": self.slat_count,
            "slot_width_mm": _round(self.slot_width),
            "slot_pitch_mm": _round(self.slot_pitch),
            "slot_length_mm": _round(self.slot_length),
            "span_mm": _round(self.span_mm),
        }


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    material: Material
    quantity: int
    width: float
    height: float
    edge_band: float
    edge_sides: tuple[str, ...]
    parts: tuple[Part, ...]
    edges: tuple[Edge, ...]
    holes: tuple[Hole, ...]
    hinge_count: int
    lock_count: int
    roller_count: int
    glass: Glass | None
    core: Core | None
    louver: Louver | None
    frame_width: float
    paint_area_m2: float

    @property
    def thickness(self) -> float:
        return self.material.thickness

    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts)

    @property
    def panel_weight_kg(self) -> float:
        return self.flat_area_m2 * (self.thickness / 1000.0) * self.material.density

    @property
    def weight_kg(self) -> float:
        extra = 0.0
        if self.glass is not None:
            extra += self.glass.weight_kg
        if self.core is not None:
            extra += self.core.weight_kg
        return self.panel_weight_kg + extra

    @property
    def edge_length_mm(self) -> float:
        return sum(edge.length for edge in self.edges)

    @property
    def cut_length_mm(self) -> float:
        length = sum(part.perimeter_mm for part in self.parts)
        if self.glass is not None:
            length += 2 * (self.glass.width + self.glass.height)
        if self.louver is not None:
            length += self.louver.slot_perimeter_mm * self.louver.slat_count
        return length

    @property
    def cnc_length_mm(self) -> float:
        length = 0.0
        if self.glass is not None:
            length += 2 * (self.glass.width + self.glass.height)
        if self.louver is not None:
            length += self.louver.slot_perimeter_mm * self.louver.slat_count
        return length

    @property
    def hardware_sets(self) -> int:
        """五金套数：每只铰链、锁具、滑轮各算一套。"""
        return self.hinge_count * (2 if CATEGORY_SPEC[self.category].get("double_hinge") else 1) + self.lock_count + self.roller_count

    @property
    def max_part_length(self) -> float:
        return max(part.length for part in self.parts)

    def processes(self) -> tuple[str, ...]:
        present = ["cut", "edge", "drill", "paint"]
        if self.cnc_length_mm > 0:
            present.append("cnc")
        if self.louver is not None:
            present.append("louver")
        if self.glass is not None:
            present.append("glass")
        if self.core is not None:
            present.append("core")
        return tuple(present)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.thickness),
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "flat_area_m2": _round(self.flat_area_m2, 6),
            "panel_weight_kg": _round(self.panel_weight_kg, 4),
            "weight_kg": _round(self.weight_kg, 4),
            "edge_band_mm": _round(self.edge_band),
            "edge_length_mm": _round(self.edge_length_mm),
            "cut_length_mm": _round(self.cut_length_mm),
            "hinge_count": self.hinge_count,
            "lock_count": self.lock_count,
            "roller_count": self.roller_count,
            "hardware_sets": self.hardware_sets,
            "paint_area_m2": _round(self.paint_area_m2, 6),
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
            "edges": [edge.to_dict() for edge in self.edges],
            "holes": [hole.to_dict() for hole in self.holes],
            "glass": self.glass.to_dict() if self.glass is not None else None,
            "core": self.core.to_dict() if self.core is not None else None,
            "louver": self.louver.to_dict() if self.louver is not None else None,
        }


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属下料部件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def louver_aspect_ok(louver: Louver, width: float, height: float) -> bool:
    return louver.slot_length <= width - 100 + 1e-9 and louver.span_mm <= height - 200 + 1e-9


def glass_area_ratio(glass: Glass, item_area_m2: float) -> float:
    return glass.area_m2 / item_area_m2 if item_area_m2 else math.inf
