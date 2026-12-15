"""酒店家具垂直的领域模型：多材料板件、饰面、人造石台面、不锈钢管件与五金。

一个单件在 ``process`` 里只展开一次：柜体板件、门板、台面、挡水、抽屉、酒架与行李架
管件各自记住材料编号；饰面面积按声明的贴面面数累加，行李架按简支梁算挠度与承载，
洗手台按台面厚度、挡水高度与盆孔净距校核防水。排版、报价、DXF、Word 都读这一份数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("fr_board", "hpl", "veneer", "solid_surface", "stainless")
BOARD_KINDS = ("fr_board", "hpl")
TOP_KINDS = ("fr_board", "hpl", "solid_surface")

DENSITY = {
    "fr_board": 700.0,
    "hpl": 700.0,
    "veneer": 700.0,
    "solid_surface": 2100.0,
    "stainless": 7850.0,
}

FIRE_RATINGS = {
    "fr_board": "B1",
    "hpl": "B1",
    "veneer": "B1",
    "solid_surface": "A2",
    "stainless": "A2",
}

ALLOWED_THICKNESS = {
    "fr_board": (18.0, 25.0),
    "hpl": (18.0, 25.0),
    "veneer": (0.6,),
    "solid_surface": (12.0, 20.0),
    "stainless": (1.0, 1.2),
}

STAINLESS_MODULUS = 193000.0  # N/mm²
GLASS_DENSITY = 2500.0
GLASS_THICKNESS = 6.0
GLASS_RATIO = 0.75  # 玻璃门可视面积占门板面积
DEFLECTION_DIVISOR = 300.0
GRAVITY = 9.81

EDGE_SIDES = ("left", "right", "top", "bottom")
DOOR_GAP_MM = 3.0
SIDE_CLEARANCE = 20.0
DRAWER_FRONT_HEIGHT = 180.0
DRAWER_SIDE_HEIGHT = 120.0

# 品类 → 中文名、结构、是否有独立台面材料、是否带洗手盆/行李架/酒架参数。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "wardrobe": {"label": "客房衣柜", "structure": "cabinet", "top": "none", "basin": False, "rack": False, "wine": False},
    "nightstand": {"label": "床头柜", "structure": "cabinet", "top": "required", "basin": False, "rack": False, "wine": False},
    "desk": {"label": "书桌", "structure": "table", "top": "required", "basin": False, "rack": False, "wine": False},
    "tv_cabinet": {"label": "电视柜", "structure": "cabinet", "top": "required", "basin": False, "rack": False, "wine": False},
    "luggage_rack": {"label": "行李架", "structure": "rack", "top": "none", "basin": False, "rack": True, "wine": False},
    "minibar": {"label": "迷你吧", "structure": "cabinet", "top": "required", "basin": False, "rack": False, "wine": False},
    "vanity": {"label": "洗手台", "structure": "cabinet", "top": "required", "basin": True, "rack": False, "wine": False},
    "sideboard": {"label": "餐边柜", "structure": "cabinet", "top": "required", "basin": False, "rack": False, "wine": False},
    "console": {"label": "玄关柜", "structure": "cabinet", "top": "required", "basin": False, "rack": False, "wine": False},
    "wine_cabinet": {"label": "酒柜", "structure": "cabinet", "top": "none", "basin": False, "rack": False, "wine": True},
}


class DesignError(ValueError):
    """设计无法分解为可加工的酒店家具。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


def side_height(height: float, ground_clearance: float, top_thickness: float) -> float:
    """柜体侧板高度：总高减离地、台面厚度与结构余量。"""
    return height - ground_clearance - top_thickness - SIDE_CLEARANCE


def door_height(side: float) -> float:
    return side - 10.0


def drawer_depth(depth: float) -> float:
    return max(depth - 80.0, 200.0)


def required_hinge_count(category: str, height: float) -> int:
    """按门高定铰链数：≤900 两铰、>900 三铰；衣柜门至少三铰。"""
    base = 2 if height <= 900.0 + 1e-9 else 3
    if category == "wardrobe":
        return max(base, 3)
    return base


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
    fire_rating: str

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    @property
    def is_board(self) -> bool:
        return self.kind in BOARD_KINDS

    @property
    def is_veneer(self) -> bool:
        return self.kind == "veneer"

    @property
    def is_solid(self) -> bool:
        return self.kind == "solid_surface"

    @property
    def is_steel(self) -> bool:
        return self.kind == "stainless"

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
            fire_rating=str(raw.get("fire_rating", FIRE_RATINGS.get(kind, ""))),
        )


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.thickness <= 0:
            raise DesignError(f"材料 {material.id} 的厚度必须为正")
        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的类型未知：{material.kind}")
        if min(material.sheet_length, material.sheet_width) <= 0:
            raise DesignError(f"材料 {material.id} 的板材尺寸必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一块下料部件。veneer_faces 是该部件需要贴木饰面的面数（0/1/2）。"""

    id: str
    key: str
    role: str
    length: float
    width: float
    material_id: str
    edge_sides: tuple[str, ...] = ()
    veneer_faces: int = 0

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

    @property
    def veneer_area_m2(self) -> float:
        return self.area_m2 * self.veneer_faces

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
            "veneer_faces": self.veneer_faces,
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
class Opening:
    """台面上的矩形开孔（洗手盆开孔）。"""

    id: str
    part_id: str
    x: float
    y: float
    width: float
    height: float

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    @property
    def perimeter_mm(self) -> float:
        return 2 * (self.width + self.height)

    def to_dict(self) -> dict[str, Any]:
        return {
            "opening_id": self.id,
            "part_id": self.part_id,
            "x_mm": _round(self.x),
            "y_mm": _round(self.y),
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "area_m2": _round(self.area_m2, 6),
        }


@dataclass(frozen=True)
class Basin:
    width: float
    height: float
    setback: float

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "setback_mm": _round(self.setback),
            "area_m2": _round(self.area_m2, 6),
        }


@dataclass(frozen=True)
class Rack:
    """行李架承重梁：按两端简支、均布载荷算挠度，按 L/300 反算承载。"""

    tube_diameter: float
    tube_wall: float
    tube_count: int
    span: float
    rated_load_kg: float

    @property
    def tube_inner_diameter(self) -> float:
        return max(self.tube_diameter - 2.0 * self.tube_wall, 0.0)

    @property
    def moment_inertia(self) -> float:
        outer = self.tube_diameter**4
        inner = self.tube_inner_diameter**4
        return math.pi * (outer - inner) / 64.0

    @property
    def deflection_limit(self) -> float:
        return self.span / DEFLECTION_DIVISOR

    @property
    def distributed_load(self) -> float:
        """每根管的均布载荷（N/mm）。"""
        return self.rated_load_kg * GRAVITY / self.tube_count / self.span

    @property
    def deflection(self) -> float:
        inertia = self.moment_inertia
        if inertia <= 0:
            return float("inf")
        return 5.0 * self.distributed_load * self.span**4 / (384.0 * STAINLESS_MODULUS * inertia)

    @property
    def capacity_kg(self) -> float:
        """按挠度限值 L/300 反算的总承载（kg）。"""
        inertia = self.moment_inertia
        if inertia <= 0 or self.span <= 0:
            return 0.0
        limit = 384.0 * STAINLESS_MODULUS * inertia * self.deflection_limit / (5.0 * self.span**4)
        return limit * self.span * self.tube_count / GRAVITY

    def to_dict(self) -> dict[str, Any]:
        return {
            "tube_diameter_mm": _round(self.tube_diameter, 1),
            "tube_wall_mm": _round(self.tube_wall),
            "tube_count": self.tube_count,
            "span_mm": _round(self.span),
            "rated_load_kg": _round(self.rated_load_kg),
            "moment_inertia_mm4": _round(self.moment_inertia, 2),
            "deflection_mm": _round(self.deflection, 4),
            "deflection_limit_mm": _round(self.deflection_limit, 4),
            "capacity_kg": _round(self.capacity_kg, 3),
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
    body: Material
    door: Material
    veneer: Material
    top: Material | None
    steel: Material | None
    shelf_count: int
    door_count: int
    drawer_count: int
    veneer_faces: int
    edge_band: float
    abrasion_cycles: int
    stain_grade: int
    ground_clearance: float
    moisture_pad: bool
    moisture_class: str
    hinge_count: int
    handle_pitch: float
    slide_length: float
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    openings: tuple[Opening, ...]
    basin: Basin | None
    rack: Rack | None
    wine_rows: int
    wine_bottles: int
    glass_door: bool

    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts)

    @property
    def materials(self) -> dict[str, Material]:
        rows: dict[str, Material] = {}
        for material in (self.body, self.door, self.veneer, self.top, self.steel):
            if material is not None:
                rows[material.id] = material
        return rows

    def _part_material(self, part: Part) -> Material:
        return self.materials[part.material_id]

    @property
    def board_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts if self._part_material(part).is_board)

    @property
    def solid_surface_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts if self._part_material(part).is_solid)

    @property
    def veneer_area_m2(self) -> float:
        return sum(part.veneer_area_m2 for part in self.parts)

    @property
    def glass_area_m2(self) -> float:
        if not (self.glass_door and self.wine_rows):
            return 0.0
        return sum(part.area_m2 for part in self.parts if part.key.startswith("door")) * GLASS_RATIO

    @property
    def panel_weight_kg(self) -> float:
        return sum(
            part.area_m2 * (self._part_material(part).thickness / 1000.0) * self._part_material(part).density
            for part in self.parts
        )

    @property
    def veneer_weight_kg(self) -> float:
        return self.veneer_area_m2 * (self.veneer.thickness / 1000.0) * self.veneer.density

    @property
    def glass_weight_kg(self) -> float:
        return self.glass_area_m2 * (GLASS_THICKNESS / 1000.0) * GLASS_DENSITY

    @property
    def weight_kg(self) -> float:
        return self.panel_weight_kg + self.veneer_weight_kg + self.glass_weight_kg

    @property
    def stainless_weight_kg(self) -> float:
        return sum(
            part.area_m2 * (self._part_material(part).thickness / 1000.0) * self._part_material(part).density
            for part in self.parts
            if self._part_material(part).is_steel
        )

    @property
    def edge_length_mm(self) -> float:
        return sum(part.edge_length_mm for part in self.parts)

    @property
    def cut_length_mm(self) -> float:
        length = sum(part.perimeter_mm for part in self.parts)
        length += sum(opening.perimeter_mm for opening in self.openings)
        return length

    @property
    def drawer_depth_mm(self) -> float:
        return drawer_depth(self.depth) if self.drawer_count else 0.0

    @property
    def required_hinge_count(self) -> int:
        door_parts = [part for part in self.parts if part.key.startswith("door")]
        return sum(required_hinge_count(self.category, part.width) for part in door_parts)

    @property
    def hardware_count(self) -> int:
        return self.hinge_count + self.door_count + self.drawer_count

    @property
    def basin_margin_mm(self) -> float:
        top = self.part("countertop")
        opening = self.openings[0] if self.openings else None
        if top is None or opening is None:
            return 0.0
        return min(
            opening.x,
            opening.y,
            top.length - (opening.x + opening.width),
            top.width - (opening.y + opening.height),
        )

    @property
    def basin_area_ratio(self) -> float:
        top = self.part("countertop")
        opening = self.openings[0] if self.openings else None
        if top is None or opening is None or top.area_m2 <= 0:
            return 0.0
        return opening.area_m2 / top.area_m2

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "structure": self.structure,
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "depth_mm": _round(self.depth),
            "body_id": self.body.id,
            "body_kind": self.body.kind,
            "body_thickness_mm": _round(self.body.thickness),
            "door_id": self.door.id,
            "door_kind": self.door.kind,
            "door_thickness_mm": _round(self.door.thickness),
            "veneer_id": self.veneer.id,
            "veneer_thickness_mm": _round(self.veneer.thickness),
            "shelf_count": self.shelf_count,
            "door_count": self.door_count,
            "drawer_count": self.drawer_count,
            "drawer_depth_mm": _round(self.drawer_depth_mm),
            "veneer_faces": self.veneer_faces,
            "edge_band_mm": _round(self.edge_band),
            "abrasion_cycles": self.abrasion_cycles,
            "stain_grade": self.stain_grade,
            "ground_clearance_mm": _round(self.ground_clearance),
            "moisture_pad": self.moisture_pad,
            "moisture_class": self.moisture_class,
            "hinge_count": self.hinge_count,
            "required_hinge_count": self.required_hinge_count,
            "handle_pitch_mm": _round(self.handle_pitch),
            "slide_length_mm": _round(self.slide_length),
            "board_area_m2": _round(self.board_area_m2, 6),
            "solid_surface_area_m2": _round(self.solid_surface_area_m2, 6),
            "veneer_area_m2": _round(self.veneer_area_m2, 6),
            "glass_area_m2": _round(self.glass_area_m2, 6),
            "panel_weight_kg": _round(self.panel_weight_kg, 4),
            "weight_kg": _round(self.weight_kg, 4),
            "edge_length_mm": _round(self.edge_length_mm),
            "cut_length_mm": _round(self.cut_length_mm),
            "stainless_weight_kg": _round(self.stainless_weight_kg, 4),
            "hardware_count": self.hardware_count,
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
            "holes": [hole.to_dict() for hole in self.holes],
            "openings": [opening.to_dict() for opening in self.openings],
        }
        if self.top is not None:
            data["top_id"] = self.top.id
            data["top_kind"] = self.top.kind
            data["top_thickness_mm"] = _round(self.top.thickness)
        if self.steel is not None:
            data["steel_id"] = self.steel.id
            data["steel_kind"] = self.steel.kind
            data["steel_thickness_mm"] = _round(self.steel.thickness)
        if self.basin is not None:
            basin = self.basin.to_dict()
            basin["min_margin_mm"] = _round(self.basin_margin_mm)
            basin["area_ratio"] = _round(self.basin_area_ratio, 4)
            data["basin"] = basin
        if self.rack is not None:
            data["rack"] = self.rack.to_dict()
        if self.category == "wine_cabinet":
            data["wine"] = {
                "rack_rows": self.wine_rows,
                "bottle_capacity": self.wine_bottles,
                "glass_door": self.glass_door,
            }
        return data


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属部件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )
