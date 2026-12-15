"""实验室家具垂直的领域模型：台面材料、柜体板材、部件、水电孔、水槽、视窗与排风。

一个单件在 ``process`` 里展开一次：台面与柜体分别用不同材料，下料部件各自记住材料编号；
通风柜与排风罩按排风量与开口面积算面风速，按风量反算管道直径与管内风速。排版、报价、
DXF、Word 与校验都读这一份部件数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

WORKTOP_KINDS = ("epoxy", "phenolic", "ceramic", "ss304", "ss316", "pp")
BODY_KINDS = ("moisture_board", "pp_board")

DENSITY = {
    "epoxy": 1900.0,
    "phenolic": 1400.0,
    "ceramic": 2300.0,
    "ss304": 7930.0,
    "ss316": 7980.0,
    "pp": 910.0,
    "moisture_board": 720.0,
    "pp_board": 930.0,
}

# 台面单位厚度承载力（kg/m²/mm）；不锈钢复合台面按固定值计。
WORKTOP_LOAD_FACTOR = {"epoxy": 13.0, "phenolic": 11.0, "ceramic": 16.0, "pp": 8.0}
WORKTOP_FIXED_CAPACITY = {"ss304": 250.0, "ss316": 250.0}

GLASS_DENSITY = 2500.0
EDGE_SIDES = ("left", "right", "top", "bottom")
# 这些材料靠焊接拼缝：PP 板、PP 台面与不锈钢台面。
WELD_KINDS = ("pp", "pp_board", "ss304", "ss316")

# 品类 → 结构、是否有台面/柜体/水槽/排风、是否带层板。structure 决定下料部件。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "lab_bench": {"label": "实验台", "structure": "bench", "worktop": True, "shelf": True},
    "fume_hood": {"label": "通风柜", "structure": "hood", "worktop": True, "sash": True, "airflow": True},
    "chemical_cabinet": {"label": "药品柜", "structure": "cabinet", "worktop": False},
    "glassware_cabinet": {"label": "器皿柜", "structure": "cabinet", "worktop": False},
    "balance_table": {"label": "天平台", "structure": "bench", "worktop": True, "balance": True, "shelf": False},
    "sink_table": {"label": "洗涤台", "structure": "bench", "worktop": True, "sink": True, "shelf": False},
    "center_bench": {"label": "中央台", "structure": "bench", "worktop": True, "shelf": True, "double": True},
    "side_bench": {"label": "边台", "structure": "bench", "worktop": True, "shelf": True},
    "reagent_shelf": {"label": "试剂架", "structure": "shelf", "worktop": False},
    "exhaust_hood": {"label": "排风罩", "structure": "exhaust", "worktop": False, "airflow": True},
}


class DesignError(ValueError):
    """设计无法分解为可加工的实验室家具。"""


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

    @property
    def is_worktop(self) -> bool:
        return self.kind in WORKTOP_KINDS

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
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 720.0))),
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
        if material.kind not in WORKTOP_KINDS and material.kind not in BODY_KINDS:
            raise DesignError(f"材料 {material.id} 的类型未知：{material.kind}")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


def worktop_capacity(kind: str, thickness: float) -> float:
    if kind in WORKTOP_FIXED_CAPACITY:
        return WORKTOP_FIXED_CAPACITY[kind]
    return WORKTOP_LOAD_FACTOR.get(kind, 0.0) * thickness


@dataclass(frozen=True)
class Part:
    id: str
    key: str
    role: str
    length: float
    width: float
    material_id: str
    edge_sides: tuple[str, ...] = ()

    @property
    def area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.length + self.width)

    def side_length(self, side: str) -> float:
        return self.length if side in ("top", "bottom") else self.width

    @property
    def edge_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.edge_sides)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "material_id": self.material_id,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "area_m2": _round(self.area_m2, 6),
            "edge_sides": list(self.edge_sides),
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
class Utility:
    kind: str
    x: float
    y: float
    diameter: float

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "x_mm": _round(self.x), "y_mm": _round(self.y), "diameter_mm": _round(self.diameter)}


@dataclass(frozen=True)
class Sink:
    width: float
    height: float
    depth: float

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "depth_mm": _round(self.depth),
            "area_m2": _round(self.area_m2, 6),
        }


@dataclass(frozen=True)
class Sash:
    width: float
    height: float
    thickness: float

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    @property
    def weight_kg(self) -> float:
        return self.area_m2 * (self.thickness / 1000.0) * GLASS_DENSITY

    def to_dict(self) -> dict[str, Any]:
        return {
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "thickness_mm": _round(self.thickness),
            "area_m2": _round(self.area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
        }


@dataclass(frozen=True)
class Airflow:
    airflow_m3h: float
    opening_width: float
    opening_height: float
    duct_diameter: float
    fan_count: int
    duct_length_m: float

    @property
    def opening_area_m2(self) -> float:
        return self.opening_width * self.opening_height / 1_000_000.0

    @property
    def face_velocity(self) -> float:
        return (self.airflow_m3h / 3600.0) / self.opening_area_m2 if self.opening_area_m2 else 0.0

    @property
    def duct_area_m2(self) -> float:
        return math.pi * (self.duct_diameter / 1000.0) ** 2 / 4.0

    @property
    def duct_velocity(self) -> float:
        return (self.airflow_m3h / 3600.0) / self.duct_area_m2 if self.duct_area_m2 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "airflow_m3h": _round(self.airflow_m3h, 1),
            "opening_width_mm": _round(self.opening_width),
            "opening_height_mm": _round(self.opening_height),
            "opening_area_m2": _round(self.opening_area_m2, 6),
            "duct_diameter_mm": _round(self.duct_diameter, 1),
            "duct_area_m2": _round(self.duct_area_m2, 6),
            "duct_length_m": _round(self.duct_length_m),
            "fan_count": self.fan_count,
            "face_velocity_m_s": _round(self.face_velocity, 4),
            "duct_velocity_m_s": _round(self.duct_velocity, 4),
        }


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    structure: str
    quantity: int
    width: float
    height: float
    depth: float
    worktop: Material | None
    body: Material | None
    medium: str
    load_kg_m2: float
    edge_band: float
    edge_overhang: float
    shelf_layers: int
    shelf_load_kg: float
    leveling_feet: int
    vibration_pad: bool
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    utilities: tuple[Utility, ...]
    sink: Sink | None
    sash: Sash | None
    airflow: Airflow | None

    @property
    def worktop_kind(self) -> str:
        return self.worktop.kind if self.worktop else "none"

    @property
    def body_kind(self) -> str:
        return self.body.kind if self.body else "none"

    @property
    def worktop_thickness(self) -> float:
        return self.worktop.thickness if self.worktop else 0.0

    @property
    def body_thickness(self) -> float:
        return self.body.thickness if self.body else 0.0

    @property
    def worktop_area_m2(self) -> float:
        if self.worktop is None:
            return 0.0
        return sum(part.area_m2 for part in self.parts if part.material_id == self.worktop.id)

    @property
    def body_area_m2(self) -> float:
        if self.body is None:
            return 0.0
        return sum(part.area_m2 for part in self.parts if part.material_id == self.body.id)

    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts)

    @property
    def panel_weight_kg(self) -> float:
        weight = 0.0
        if self.worktop is not None:
            weight += self.worktop_area_m2 * (self.worktop.thickness / 1000.0) * self.worktop.density
        if self.body is not None:
            weight += self.body_area_m2 * (self.body.thickness / 1000.0) * self.body.density
        return weight

    @property
    def weight_kg(self) -> float:
        extra = self.sash.weight_kg if self.sash is not None else 0.0
        return self.panel_weight_kg + extra

    @property
    def edge_length_mm(self) -> float:
        return sum(part.edge_length_mm for part in self.parts)

    @property
    def weld_length_mm(self) -> float:
        """焊接米数：PP 与不锈钢部件按半周长计焊缝。"""
        total = 0.0
        for part in self.parts:
            material = self.worktop if (self.worktop is not None and part.material_id == self.worktop.id) else self.body
            if material is not None and material.kind in WELD_KINDS:
                total += part.perimeter_mm * 0.5
        return total

    @property
    def cut_length_mm(self) -> float:
        length = sum(part.perimeter_mm for part in self.parts)
        if self.sink is not None:
            length += 2.0 * (self.sink.width + self.sink.height)
        if self.sash is not None:
            length += 2.0 * (self.sash.width + self.sash.height)
        return length

    @property
    def door_count(self) -> int:
        return sum(1 for part in self.parts if part.key.startswith("door"))

    @property
    def hinge_count(self) -> int:
        return 2 * self.door_count

    @property
    def handle_count(self) -> int:
        return self.door_count

    @property
    def hardware_sets(self) -> int:
        return self.hinge_count + self.handle_count

    @property
    def utility_count(self) -> int:
        return len(self.utilities)

    @property
    def fan_count(self) -> int:
        return self.airflow.fan_count if self.airflow else 0

    @property
    def duct_length_m(self) -> float:
        return self.airflow.duct_length_m if self.airflow else 0.0

    @property
    def face_velocity(self) -> float:
        return self.airflow.face_velocity if self.airflow else 0.0

    @property
    def duct_velocity(self) -> float:
        return self.airflow.duct_velocity if self.airflow else 0.0

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "structure": self.structure,
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "depth_mm": _round(self.depth),
            "worktop_kind": self.worktop_kind,
            "worktop_thickness_mm": _round(self.worktop_thickness),
            "body_kind": self.body_kind,
            "body_thickness_mm": _round(self.body_thickness),
            "medium": self.medium,
            "load_kg_m2": _round(self.load_kg_m2),
            "edge_band_mm": _round(self.edge_band),
            "edge_overhang_mm": _round(self.edge_overhang),
            "worktop_area_m2": _round(self.worktop_area_m2, 6),
            "body_area_m2": _round(self.body_area_m2, 6),
            "panel_weight_kg": _round(self.panel_weight_kg, 4),
            "weight_kg": _round(self.weight_kg, 4),
            "edge_length_mm": _round(self.edge_length_mm),
            "weld_length_mm": _round(self.weld_length_mm),
            "cut_length_mm": _round(self.cut_length_mm),
            "shelf_layers": self.shelf_layers,
            "shelf_load_kg": _round(self.shelf_load_kg),
            "leveling_feet": self.leveling_feet,
            "vibration_pad": self.vibration_pad,
            "hinge_count": self.hinge_count,
            "handle_count": self.handle_count,
            "hardware_sets": self.hardware_sets,
            "utility_count": self.utility_count,
            "fan_count": self.fan_count,
            "duct_length_m": _round(self.duct_length_m),
            "face_velocity_m_s": _round(self.face_velocity, 4),
            "duct_velocity_m_s": _round(self.duct_velocity, 4),
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
            "holes": [hole.to_dict() for hole in self.holes],
            "utilities": [utility.to_dict() for utility in self.utilities],
            "sink": self.sink.to_dict() if self.sink is not None else None,
            "sash": self.sash.to_dict() if self.sash is not None else None,
            "airflow": self.airflow.to_dict() if self.airflow is not None else None,
        }


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属下料部件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def inner_parts(item: Item) -> tuple[Part, ...]:
    """台面部件（含水槽所在台面），供水电孔与开槽校核使用。"""
    if item.worktop is None:
        return ()
    return tuple(part for part in item.parts if part.material_id == item.worktop.id)
