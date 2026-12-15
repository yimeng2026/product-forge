"""钣金垂直的领域模型：材料、折弯、孔、零件。

展开计算用 90° 折弯的常规公式：折弯余量 BA = θ(R + K·T)，外补偿 OSSB = R + T，
折弯扣除 BD = 2·OSSB − BA；一段翻边的展开增量是 h − BD。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

K_FACTOR = 0.44
EDGES = ("left", "right", "top", "bottom")
FINISHES = ("none", "powder", "galvanized", "anodized")
GRADE_DENSITY = {"SPCC": 7850.0, "SGCC": 7850.0, "SUS304": 7930.0, "AL5052": 2680.0}


class DesignError(ValueError):
    """设计无法分解为可制造的零件。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    grade: str
    thickness: float
    sheet_length: float
    sheet_width: float
    price_per_kg: float
    density: float
    bend_radius_factor: float

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Material":
        sheet = raw["sheet"]
        grade = str(raw["grade"])
        thickness = float(raw["thickness"])
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            grade=grade,
            thickness=thickness,
            sheet_length=float(sheet["length"]),
            sheet_width=float(sheet["width"]),
            price_per_kg=float(raw["price_per_kg"]),
            density=float(raw.get("density_kg_m3", GRADE_DENSITY.get(grade, 7850.0))),
            bend_radius_factor=float(raw.get("bend_radius_factor", 1.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "grade": self.grade,
            "thickness_mm": _round(self.thickness),
            "sheet_length_mm": _round(self.sheet_length),
            "sheet_width_mm": _round(self.sheet_width),
            "price_per_kg": self.price_per_kg,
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
    setback: float
    deduction: float
    line_offset: float  # 折弯线到该侧展开边的距离
    axis: str  # 折弯线方向：x 表示竖线（沿 Y 延伸）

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
    shape: str
    diameter: float | None
    length: float | None
    width: float | None
    flat_x: float
    flat_y: float

    @property
    def radius(self) -> float:
        """包容半径：圆孔取半径，腰形孔取对角一半。"""
        if self.shape == "round":
            return float(self.diameter or 0.0) / 2.0
        length = float(self.length or 0.0)
        width = float(self.width or 0.0)
        return math.hypot(length, width) / 2.0

    @property
    def contour_length(self) -> float:
        if self.shape == "round":
            return math.pi * float(self.diameter or 0.0)
        length = float(self.length or 0.0)
        width = float(self.width or 0.0)
        return 2 * (length - width) + math.pi * width

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "shape": self.shape, "x_mm": _round(self.x), "y_mm": _round(self.y)}
        if self.shape == "round":
            data["diameter_mm"] = _round(float(self.diameter or 0.0))
        else:
            data["length_mm"] = _round(float(self.length or 0.0))
            data["width_mm"] = _round(float(self.width or 0.0))
        return data


@dataclass(frozen=True)
class Part:
    id: str
    name: str
    category: str
    material: Material
    quantity: int
    width: float
    height: float
    thickness: float
    radius: float
    flat_width: float
    flat_height: float
    bends: tuple[Bend, ...]
    holes: tuple[Hole, ...]
    weld_length_mm: float
    finish: str

    @property
    def flat_area_m2(self) -> float:
        return self.flat_width * self.flat_height / 1_000_000.0

    @property
    def weight_kg(self) -> float:
        return self.flat_area_m2 * (self.thickness / 1000.0) * self.material.density

    @property
    def cut_length_mm(self) -> float:
        return 2 * (self.flat_width + self.flat_height) + sum(hole.contour_length for hole in self.holes)

    @property
    def bend_line_count(self) -> int:
        return len(self.bends)

    @property
    def main_face(self) -> tuple[float, float, float, float]:
        """展开图上主面的矩形（x0, y0, x1, y1）。"""
        offset_x = sum(b.height - b.deduction for b in self.bends if b.edge == "left")
        offset_y = sum(b.height - b.deduction for b in self.bends if b.edge == "bottom")
        return (offset_x, offset_y, offset_x + self.width, offset_y + self.height)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "name": self.name,
            "category": self.category,
            "material_id": self.material.id,
            "grade": self.material.grade,
            "thickness_mm": _round(self.thickness),
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "flat_width_mm": _round(self.flat_width),
            "flat_height_mm": _round(self.flat_height),
            "flat_area_m2": _round(self.flat_area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "radius_mm": _round(self.radius),
            "bend_count": self.bend_line_count,
            "bends": [bend.to_dict() for bend in self.bends],
            "holes": [hole.to_dict() for hole in self.holes],
            "cut_length_mm": _round(self.cut_length_mm),
            "weld_length_mm": _round(self.weld_length_mm),
            "finish": self.finish,
        }
