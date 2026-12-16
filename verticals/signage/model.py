"""标识/亚克力垂直的领域模型：材料、折弯、孔、LED 槽、单件。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from core.fab.cost import money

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
            "thickness_mm": money(self.thickness, 3),
            "sheet_length_mm": money(self.sheet_length, 3),
            "sheet_width_mm": money(self.sheet_width, 3),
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
            "height_mm": money(self.height, 3),
            "angle_deg": money(self.angle, 3),
            "radius_mm": money(self.radius, 3),
            "allowance_mm": money(self.allowance, 3),
            "deduction_mm": money(self.deduction, 3),
            "line_offset_mm": money(self.line_offset, 3),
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
        return {"id": self.id, "x_mm": money(self.x, 3), "y_mm": money(self.y, 3), "diameter_mm": money(self.diameter, 3)}


@dataclass(frozen=True)
class LedChannel:
    count: int
    width: float
    depth: float

    def to_dict(self) -> dict[str, Any]:
        return {"count": self.count, "channel_width_mm": money(self.width, 3), "channel_depth_mm": money(self.depth, 3)}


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
            "thickness_mm": money(self.material.thickness, 3),
            "quantity": self.quantity,
            "width_mm": money(self.width, 3),
            "height_mm": money(self.height, 3),
            "flat_width_mm": money(self.flat_width, 3),
            "flat_height_mm": money(self.flat_height, 3),
            "flat_area_m2": money(self.flat_area_m2, 6),
            "weight_kg": money(self.weight_kg, 4),
            "text_height_mm": money(self.text_height, 3),
            "stroke_width_mm": money(self.stroke_width, 3),
            "engrave_depth_mm": money(self.engrave_depth, 3),
            "engrave_length_mm": money(self.engrave_length, 3),
            "uv_area_m2": money(self.uv_area_m2, 6),
            "glue_length_mm": money(self.glue_length_mm, 3),
            "radius_mm": money(self.radius, 3),
            "bends": [bend.to_dict() for bend in self.bends],
            "holes": [hole.to_dict() for hole in self.holes],
            "led": self.led.to_dict() if self.led else None,
            "cut_length_mm": money(self.cut_length_mm, 3),
        }
