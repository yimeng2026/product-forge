"""石材/玻璃垂直的领域模型：材料、边缘造型、倒角、开孔、单件。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

EDGES = ("L1", "L2", "W1", "W2")
KINDS = ("granite", "marble", "quartz", "glass")
PROFILES = ("flat", "polished", "bevel", "bullnose", "ogee")
OPENING_KINDS = ("sink", "hob", "socket")
KIND_DENSITY = {"granite": 2700.0, "marble": 2700.0, "quartz": 2400.0, "glass": 2500.0}


class DesignError(ValueError):
    """设计无法分解为可加工的单件。"""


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
    def is_glass(self) -> bool:
        return self.kind == "glass"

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
            density=float(raw.get("density_kg_m3", KIND_DENSITY.get(kind, 2700.0))),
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
            raise DesignError(f"材料 {material.id} 的厚度必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Chamfer:
    id: str
    edge: str
    size: float
    length: float

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "edge": self.edge, "size_mm": _round(self.size), "length_mm": _round(self.length)}


@dataclass(frozen=True)
class Cutout:
    id: str
    x: float
    y: float
    width: float
    height: float
    kind: str

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.x + self.width, self.y + self.height)

    @property
    def area_mm2(self) -> float:
        return self.width * self.height

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.width + self.height)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "x_mm": _round(self.x),
            "y_mm": _round(self.y),
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
        }


@dataclass(frozen=True)
class Hole:
    id: str
    x: float
    y: float
    diameter: float

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        radius = self.diameter / 2
        return (self.x - radius, self.y - radius, self.x + radius, self.y + radius)

    @property
    def area_mm2(self) -> float:
        return math.pi * (self.diameter / 2) ** 2

    @property
    def perimeter_mm(self) -> float:
        return math.pi * self.diameter

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "x_mm": _round(self.x), "y_mm": _round(self.y), "diameter_mm": _round(self.diameter)}


@dataclass(frozen=True)
class Piece:
    id: str
    name: str
    category: str
    material: Material
    quantity: int
    width: float
    height: float
    edge_profile: str
    profiled_edges: tuple[str, ...]
    chamfers: tuple[Chamfer, ...]
    cutouts: tuple[Cutout, ...]
    holes: tuple[Hole, ...]

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    @property
    def weight_kg(self) -> float:
        return self.area_m2 * (self.material.thickness / 1000.0) * self.material.density

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.width + self.height)

    @property
    def edge_lengths(self) -> dict[str, float]:
        return {"L1": self.width, "L2": self.width, "W1": self.height, "W2": self.height}

    @property
    def profiled_length_mm(self) -> float:
        return sum(self.edge_lengths[edge] for edge in self.profiled_edges)

    @property
    def chamfer_length_mm(self) -> float:
        return sum(chamfer.length for chamfer in self.chamfers)

    @property
    def openings_area_mm2(self) -> float:
        return sum(cutout.area_mm2 for cutout in self.cutouts) + sum(hole.area_mm2 for hole in self.holes)

    @property
    def cut_length_mm(self) -> float:
        return (
            self.perimeter_mm
            + sum(cutout.perimeter_mm for cutout in self.cutouts)
            + sum(hole.perimeter_mm for hole in self.holes)
        )

    @property
    def opening_rects(self) -> list[tuple[str, tuple[float, float, float, float]]]:
        rects: list[tuple[str, tuple[float, float, float, float]]] = [("cutout", cutout.bounds) for cutout in self.cutouts]
        rects += [("hole", hole.bounds) for hole in self.holes]
        return rects

    def to_dict(self) -> dict[str, Any]:
        return {
            "piece_id": self.id,
            "name": self.name,
            "category": self.category,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.material.thickness),
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "area_m2": _round(self.area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "edge_profile": self.edge_profile,
            "profiled_edges": list(self.profiled_edges),
            "profiled_length_mm": _round(self.profiled_length_mm),
            "chamfer_length_mm": _round(self.chamfer_length_mm),
            "chamfers": [chamfer.to_dict() for chamfer in self.chamfers],
            "cutouts": [cutout.to_dict() for cutout in self.cutouts],
            "holes": [hole.to_dict() for hole in self.holes],
            "cut_length_mm": _round(self.cut_length_mm),
            "openings_area_m2": _round(self.openings_area_mm2 / 1_000_000.0, 6),
        }


def rect_gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """两个矩形之间的净距（相交或接触时为 0）。"""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)
