"""金属吊顶/墙面垂直的领域模型：铝板、折边、冲孔、涂层与配件。

板材的主面尺寸与四面折边在 ``process`` 里只展开一次；平顶尺寸、折弯线、冲孔位置、
涂层面积与龙骨用量都从这一份数据派生。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("aluminum", "acp", "honeycomb")
COATINGS = ("pvdf", "powder")
EDGES = ("left", "right", "top", "bottom")
K_FACTOR = 0.44

DENSITY = {"aluminum": 2700.0, "acp": 1450.0, "honeycomb": 600.0}
RADIUS_FACTOR = {"aluminum": 1.0, "acp": 1.0, "honeycomb": 0.4}
STANDARD_THICKNESS = {
    "aluminum": (1.0, 1.5, 2.0, 2.5, 3.0),
    "acp": (3.0, 4.0),
    "honeycomb": (10.0, 15.0, 20.0),
}

# 品类 → 应用部位、每平方米龙骨与吊件用量、是否焊接、涂层默认兼容。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "aluminum_clip_in": {"label": "铝扣板", "application": "ceiling", "keel_m_per_m2": 2.5, "hanger_per_m2": 2.2},
    "aluminum_baffle": {"label": "铝方通", "application": "ceiling", "keel_m_per_m2": 1.8, "hanger_per_m2": 1.2},
    "aluminum_grille": {"label": "铝格栅", "application": "ceiling", "keel_m_per_m2": 2.2, "hanger_per_m2": 1.8},
    "aluminum_clip": {"label": "铝挂片", "application": "ceiling", "keel_m_per_m2": 2.0, "hanger_per_m2": 1.5},
    "honeycomb_panel": {"label": "蜂窝铝板", "application": "wall", "keel_m_per_m2": 1.6, "hanger_per_m2": 1.4},
    "aluminum_solid": {"label": "铝单板", "application": "wall", "keel_m_per_m2": 1.5, "hanger_per_m2": 1.2, "welded": True},
    "acp": {"label": "铝塑板", "application": "wall", "keel_m_per_m2": 1.5, "hanger_per_m2": 1.2},
    "metal_ceiling": {"label": "金属吊顶", "application": "ceiling", "keel_m_per_m2": 2.5, "hanger_per_m2": 2.2},
    "wall_panel": {"label": "墙面铝板", "application": "wall", "keel_m_per_m2": 1.2, "hanger_per_m2": 1.0},
    "access_panel": {"label": "检修口", "application": "ceiling", "keel_m_per_m2": 0.8, "hanger_per_m2": 0.6},
}


class DesignError(ValueError):
    """设计无法展开为可加工的金属板件。"""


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
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 2700.0))),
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
    kind: str

    @property
    def radius(self) -> float:
        return self.diameter / 2.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "x_mm": _round(self.x),
            "y_mm": _round(self.y),
            "diameter_mm": _round(self.diameter),
            "kind": self.kind,
        }


@dataclass(frozen=True)
class Perforation:
    rows: int
    cols: int
    diameter: float
    margin: float
    pitch_x: float
    pitch_y: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "rows": self.rows,
            "cols": self.cols,
            "diameter_mm": _round(self.diameter),
            "margin_mm": _round(self.margin),
            "pitch_x_mm": _round(self.pitch_x),
            "pitch_y_mm": _round(self.pitch_y),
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
    coating: str
    radius: float
    flat_width: float
    flat_height: float
    bends: tuple[Bend, ...]
    holes: tuple[Hole, ...]
    perforation: Perforation | None
    keel_spacing: float
    weld_length_mm: float
    coating_area_m2: float

    @property
    def thickness(self) -> float:
        return self.material.thickness

    @property
    def flat_area_m2(self) -> float:
        return self.flat_width * self.flat_height / 1_000_000.0

    @property
    def weight_kg(self) -> float:
        return self.flat_area_m2 * (self.thickness / 1000.0) * self.material.density

    @property
    def offset_x(self) -> float:
        return sum(bend.height - bend.deduction for bend in self.bends if bend.edge == "left")

    @property
    def offset_y(self) -> float:
        return sum(bend.height - bend.deduction for bend in self.bends if bend.edge == "bottom")

    @property
    def bend_length_mm(self) -> float:
        length = 0.0
        for bend in self.bends:
            length += self.height if bend.edge in ("left", "right") else self.width
        return length

    @property
    def cut_length_mm(self) -> float:
        return 2 * (self.flat_width + self.flat_height) + sum(math.pi * hole.diameter for hole in self.holes)

    @property
    def keel_length_m(self) -> float:
        return self.flat_area_m2 * float(CATEGORY_SPEC[self.category]["keel_m_per_m2"])

    @property
    def hanger_count(self) -> int:
        return int(round(self.flat_area_m2 * float(CATEGORY_SPEC[self.category]["hanger_per_m2"])))

    def processes(self) -> tuple[str, ...]:
        present = ["cut", "bend", "coat"]
        if self.holes:
            present.append("punch")
        if self.weld_length_mm > 0:
            present.append("weld")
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
            "coating": self.coating,
            "radius_mm": _round(self.radius),
            "flat_width_mm": _round(self.flat_width),
            "flat_height_mm": _round(self.flat_height),
            "flat_area_m2": _round(self.flat_area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "cut_length_mm": _round(self.cut_length_mm),
            "bend_length_mm": _round(self.bend_length_mm),
            "hole_count": len(self.holes),
            "keel_spacing_mm": _round(self.keel_spacing),
            "weld_length_mm": _round(self.weld_length_mm),
            "coating_area_m2": _round(self.coating_area_m2, 6),
            "bends": [bend.to_dict() for bend in self.bends],
            "holes": [hole.to_dict() for hole in self.holes],
            "perforation": self.perforation.to_dict() if self.perforation is not None else None,
        }
