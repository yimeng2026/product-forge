"""标识/亚克力垂直的领域模型：材料、折弯、孔、LED 槽、单件。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

K_FACTOR = 0.5  # 亚克力/PVC 热弯的中性层系数
KINDS = ("acrylic", "pvc", "acp", "stainless")
EDGES = ("left", "right", "top", "bottom")
STANDARD_THICKNESS = {
    "acrylic": (3.0, 5.0, 8.0, 10.0),
    "pvc": (5.0, 10.0),
    "acp": (3.0,),
    "stainless": (1.0, 1.2),
}
RADIUS_FACTOR = {"acrylic": 2.0, "pvc": 1.5, "acp": 1.0, "stainless": 1.0}
DENSITY = {"acrylic": 1190.0, "pvc": 1400.0, "acp": 1450.0, "stainless": 7900.0}


class DesignError(ValueError):
    """设计无法分解为可加工的标识件。"""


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
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 1200.0))),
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
class Bend:
    id: str
    edge: str
    height: float
    angle: float
    radius: float
    allowance: float
    deduction: float
    line_offset: float
    axis: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "edge": self.edge,
            "height_mm": _round(self.height),
            "angle_deg": _round(self.angle),
            "radius_mm": _round(self.radius),
            "allowance_mm": _round(self.allowance),
            "deduction_mm": _round(self.deduction),
            "line_offset_mm": _round(self.line_offset),
            "axis": self.axis,
        }


@dataclass(frozen=True)
class Hole:
    id: str
    x: float
    y: float
    diameter: float
    flat_x: float
    flat_y: float

    @property
    def radius(self) -> float:
        return self.diameter / 2.0

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "x_mm": _round(self.x), "y_mm": _round(self.y), "diameter_mm": _round(self.diameter)}


@dataclass(frozen=True)
class LedChannel:
    count: int
    width: float
    depth: float

    def to_dict(self) -> dict[str, Any]:
        return {"count": self.count, "channel_width_mm": _round(self.width), "channel_depth_mm": _round(self.depth)}


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    material: Material
    quantity: int
    width: float
    height: float
    text_height: float
    stroke_width: float
    engrave_depth: float
    engrave_length: float
    uv_area_m2: float
    glue_length_mm: float
    radius: float
    flat_width: float
    flat_height: float
    bends: tuple[Bend, ...]
    holes: tuple[Hole, ...]
    led: LedChannel | None

    @property
    def flat_area_m2(self) -> float:
        return self.flat_width * self.flat_height / 1_000_000.0

    @property
    def weight_kg(self) -> float:
        return self.flat_area_m2 * (self.material.thickness / 1000.0) * self.material.density

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.flat_width + self.flat_height)

    @property
    def cut_length_mm(self) -> float:
        return self.perimeter_mm + sum(math.pi * hole.diameter for hole in self.holes)

    @property
    def bend_line_count(self) -> int:
        return len(self.bends)

    @property
    def main_face(self) -> tuple[float, float, float, float]:
        offset_x = sum(bend.height - bend.deduction for bend in self.bends if bend.edge == "left")
        offset_y = sum(bend.height - bend.deduction for bend in self.bends if bend.edge == "bottom")
        return (offset_x, offset_y, offset_x + self.width, offset_y + self.height)

    def processes(self) -> tuple[str, ...]:
        present = []
        if self.engrave_length > 0:
            present.append("engrave")
        if self.uv_area_m2 > 0:
            present.append("uv")
        if self.bends:
            present.append("bend")
        if self.led is not None and self.led.count > 0:
            present.append("led")
        if self.glue_length_mm > 0:
            present.append("glue")
        return tuple(present)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.material.thickness),
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "flat_width_mm": _round(self.flat_width),
            "flat_height_mm": _round(self.flat_height),
            "flat_area_m2": _round(self.flat_area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "text_height_mm": _round(self.text_height),
            "stroke_width_mm": _round(self.stroke_width),
            "engrave_depth_mm": _round(self.engrave_depth),
            "engrave_length_mm": _round(self.engrave_length),
            "uv_area_m2": _round(self.uv_area_m2, 6),
            "glue_length_mm": _round(self.glue_length_mm),
            "radius_mm": _round(self.radius),
            "bends": [bend.to_dict() for bend in self.bends],
            "holes": [hole.to_dict() for hole in self.holes],
            "led": self.led.to_dict() if self.led else None,
            "cut_length_mm": _round(self.cut_length_mm),
        }
