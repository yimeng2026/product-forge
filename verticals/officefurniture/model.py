"""办公家具垂直的领域模型：多材质下料部件、五金孔位、人机尺寸与柜体承载。

一个单件在 ``process`` 里只展开一次：桌类按台面 + 两侧板 + 前挡板拆件，柜类按顶底板 /
侧板 / 背板 / 门板 / 层板 / 抽屉面板拆件，屏风按铝框 + 布面板 + 台面挂板拆件。桌下净空、
走线孔数、屏风模块数、层板承载、铰链数、钢件重量都由尺寸与板厚算出，排版、报价、DXF、
Word 与校验都读这一份部件数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

# 材料大类。板材（三聚氰胺板 / 防火板）与钢板上标准板，铝型材按米、布艺按面积。
KINDS = ("melamine", "hpl", "steel", "aluminum", "fabric")
SHEET_KINDS = ("melamine", "hpl", "steel")
BOARD_KINDS = ("melamine", "hpl")
FINISHES = ("melamine", "hpl", "powder", "anodized", "none")

# kg/m³
DENSITY = {
    "melamine": 700.0,
    "hpl": 700.0,
    "steel": 7850.0,
    "aluminum": 2700.0,
    "fabric": 330.0,
}

# 材料大类 → 防火等级（板材 B1、钢件 A2、布艺 B1、铝 A2）。
FIRE_RATING_BY_KIND = {
    "melamine": "B1",
    "hpl": "B1",
    "steel": "A2",
    "aluminum": "A2",
    "fabric": "B1",
}

# 常备厚度：板材 18/25 mm，钢板 1.0/1.2/1.5/2.0 mm。
BOARD_THICKNESS = (18.0, 25.0)
STEEL_THICKNESS = (1.0, 1.2, 1.5, 2.0)

# 钢制柜层板承载：板厚 → 单层承载（kg）。板材按 18/25 mm 记。
SHELF_CAPACITY_KG: dict[str, dict[float, float]] = {
    "steel": {1.0: 30.0, 1.2: 40.0, 1.5: 55.0, 2.0: 75.0},
    "melamine": {18.0: 25.0, 25.0: 40.0},
    "hpl": {18.0: 25.0, 25.0: 40.0},
}

# 品类 → 结构、外形特征。structure 决定下料部件与开孔方式。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "office_desk": {"label": "办公桌", "structure": "desk"},
    "workstation": {"label": "工作站", "structure": "workstation"},
    "screen": {"label": "屏风", "structure": "screen"},
    "file_cabinet": {"label": "文件柜", "structure": "cabinet"},
    "meeting_table": {"label": "会议桌", "structure": "desk"},
    "training_table": {"label": "培训桌", "structure": "desk", "folding": True},
    "reception_desk": {"label": "接待台", "structure": "desk", "full_front": True},
    "storage_cabinet": {"label": "储物柜", "structure": "cabinet"},
    "height_adjustable_desk": {"label": "升降桌", "structure": "desk", "lift": True},
    "executive_desk": {"label": "主管桌", "structure": "desk"},
}

DESK_STRUCTURES = ("desk", "workstation")
SCREEN_STRUCTURES = ("screen", "workstation")

# 台面挂板 / 布面板的固定尺寸与屏风模块上限。
HANGING_BOARD_HEIGHT_MM = 300.0
SCREEN_FRAME_RAIL_MM = 80.0
MODULE_MAX_WIDTH_MM = 1200.0

# 走线孔按台面长度每 1.2 m 一个。
CABLE_HOLE_SPACING_MM = 1200.0

# 五金：铰链数按门高分档（≤900 mm 两铰、>900 mm 三铰）。
HINGE_TALL_DOOR_MM = 900.0
HINGES_LOW_DOOR = 2
HINGES_TALL_DOOR = 3


class DesignError(ValueError):
    """设计无法分解为可加工的下料部件与五金。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


def _ceil(value: float) -> int:
    """向上取整，先抹掉浮点尾差，避免 12.000000001 变 13。"""
    return int(math.ceil(round(float(value), 9)))


def required_cable_holes(width_mm: float) -> int:
    """走线孔数量：台面长度每 1.2 m 一个，不足一段按一个算。"""
    return max(_ceil(width_mm / CABLE_HOLE_SPACING_MM), 1)


def required_screen_modules(width_mm: float) -> int:
    """屏风模块数：ceil(总宽 / 1200)。"""
    return max(_ceil(width_mm / MODULE_MAX_WIDTH_MM), 1)


def required_hinges(door_height_mm: float) -> int:
    """铰链数按门高：≤900 mm 两铰，>900 mm 三铰；没有门时为 0。"""
    if door_height_mm <= 0:
        return 0
    return HINGES_LOW_DOOR if door_height_mm <= HINGE_TALL_DOOR_MM else HINGES_TALL_DOOR


def shelf_capacity(kind: str, thickness: float) -> float:
    """按材料大类与板厚折算单层承载（kg），未知组合返回 0。"""
    table = SHELF_CAPACITY_KG.get(kind, {})
    for key, value in table.items():
        if abs(float(key) - float(thickness)) <= 1e-6:
            return float(value)
    return 0.0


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
    fire_rating: str
    price_per_m: float = 0.0
    mass_per_m: float = 0.0

    @property
    def sheeted(self) -> bool:
        return self.kind in SHEET_KINDS

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Material":
        kind = str(raw["kind"])
        sheet = raw.get("sheet") or {}
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            kind=kind,
            thickness=float(raw["thickness"]),
            sheet_length=float(sheet.get("length", 0.0)),
            sheet_width=float(sheet.get("width", 0.0)),
            price_per_m2=float(raw.get("price_per_m2", 0.0)),
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 700.0))),
            finish=str(raw["finish"]),
            fire_rating=str(raw.get("fire_rating", FIRE_RATING_BY_KIND.get(kind, ""))),
            price_per_m=float(raw.get("price_per_m", 0.0)),
            mass_per_m=float(raw.get("mass_per_m", 0.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "thickness_mm": _round(self.thickness),
            "finish": self.finish,
            "fire_rating": self.fire_rating,
            "price_per_m2": self.price_per_m2,
            "density_kg_m3": _round(self.density, 1),
            "price_per_m": _round(self.price_per_m, 2),
            "mass_per_m": _round(self.mass_per_m, 3),
        }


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
        if material.finish not in FINISHES:
            raise DesignError(f"材料 {material.id} 的表面处理未知：{material.finish}")
        if material.price_per_m2 <= 0 and material.price_per_m <= 0:
            raise DesignError(f"材料 {material.id} 的单价必须为正")
        if material.sheeted and (material.sheet_length <= 0 or material.sheet_width <= 0):
            raise DesignError(f"材料 {material.id} 缺少板材规格（{material.kind} 需按张下料）")
        if material.kind == "aluminum" and material.mass_per_m <= 0:
            raise DesignError(f"型材 {material.id} 缺少每米重量 mass_per_m")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一块下料部件。``quantity`` 是该单件需要的片数，长宽是单片尺寸。"""

    id: str
    key: str
    role: str
    material_id: str
    kind: str
    length: float
    width: float
    quantity: int = 1
    edge_band_sides: tuple[str, ...] = ()
    bend_sides: tuple[str, ...] = ()
    corner_treated: bool = False

    @property
    def nestable(self) -> bool:
        return self.kind in SHEET_KINDS

    @property
    def unit_area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    @property
    def area_m2(self) -> float:
        return self.unit_area_m2 * self.quantity

    @property
    def unit_perimeter_mm(self) -> float:
        return 2.0 * (self.length + self.width)

    @property
    def perimeter_mm(self) -> float:
        return self.unit_perimeter_mm * self.quantity

    def side_length(self, side: str) -> float:
        return self.length if side in ("top", "bottom") else self.width

    @property
    def edge_band_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.edge_band_sides) * self.quantity

    @property
    def bend_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.bend_sides) * self.quantity

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "material_id": self.material_id,
            "kind": self.kind,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "quantity": self.quantity,
            "area_m2": _round(self.area_m2, 6),
            "edge_band_sides": list(self.edge_band_sides),
            "bend_sides": list(self.bend_sides),
            "corner_treated": self.corner_treated,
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
class Item:
    id: str
    name: str
    category: str
    structure: str
    material: Material
    materials: tuple[Material, ...]
    quantity: int
    width: float
    depth: float
    height: float
    beam_height: float
    shelf_count: int
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    cable_hole_count: int
    cable_hole_diameter: float
    cable_hole_edge_margin: float
    screen_width: float
    screen_height: float
    module_width: float
    module_count: int
    shelf_load_kg: float
    open_drawers: int
    counterweight_kg: float
    system_hole_spacing: float
    system_hole_offset: float
    system_hole_diameter: float
    hinge_count: int
    drawer_count: int
    drawer_depth: float
    slide_length: float
    corner_radius: float
    lift_stroke: float
    lift_min_height: float
    lift_max_height: float
    lift_speed: float
    lift_load: float
    frame_length_mm: float

    # ---- 基础属性 -------------------------------------------------------
    @property
    def thickness(self) -> float:
        return self.material.thickness

    @property
    def kind(self) -> str:
        return self.material.kind

    @property
    def finish(self) -> str:
        return self.material.finish

    @property
    def fire_rating(self) -> str:
        return self.material.fire_rating

    def material_of(self, material_id: str) -> Material | None:
        return next((material for material in self.materials if material.id == material_id), None)

    def parts_of(self, *kinds: str) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.kind in kinds)

    @property
    def sheet_parts(self) -> tuple[Part, ...]:
        return self.parts_of(*SHEET_KINDS)

    @property
    def board_parts(self) -> tuple[Part, ...]:
        return self.parts_of(*BOARD_KINDS)

    @property
    def steel_parts(self) -> tuple[Part, ...]:
        return self.parts_of("steel")

    @property
    def fabric_parts(self) -> tuple[Part, ...]:
        return self.parts_of("fabric")

    # ---- 面积与重量 -----------------------------------------------------
    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.sheet_parts)

    @property
    def board_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.board_parts)

    @property
    def steel_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.steel_parts)

    @property
    def fabric_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.fabric_parts)

    def _weight_of(self, parts: tuple[Part, ...]) -> float:
        total = 0.0
        for part in parts:
            material = self.material_of(part.material_id)
            if material is None:
                continue
            total += part.area_m2 * (material.thickness / 1000.0) * material.density
        return total

    @property
    def board_weight_kg(self) -> float:
        return self._weight_of(self.board_parts)

    @property
    def steel_weight_kg(self) -> float:
        return self._weight_of(self.steel_parts)

    @property
    def fabric_weight_kg(self) -> float:
        return self._weight_of(self.fabric_parts)

    @property
    def aluminum_weight_kg(self) -> float:
        for material in self.materials:
            if material.kind == "aluminum":
                return self.aluminum_length_m * material.mass_per_m
        return 0.0

    @property
    def weight_kg(self) -> float:
        return self.board_weight_kg + self.steel_weight_kg + self.fabric_weight_kg + self.aluminum_weight_kg

    @property
    def aluminum_length_m(self) -> float:
        return self.frame_length_mm / 1000.0

    # ---- 工艺长度 -------------------------------------------------------
    @property
    def cut_length_mm(self) -> float:
        return sum(part.perimeter_mm for part in self.parts)

    @property
    def edge_band_length_mm(self) -> float:
        return sum(part.edge_band_length_mm for part in self.parts)

    @property
    def bend_length_mm(self) -> float:
        return sum(part.bend_length_mm for part in self.parts)

    @property
    def paint_area_m2(self) -> float:
        return 2.0 * self.steel_area_m2 if self.steel_parts else 0.0

    @property
    def hole_count(self) -> int:
        return len(self.holes)

    # ---- 人机与五金 -----------------------------------------------------
    @property
    def knee_clearance_height(self) -> float:
        return self.height - self.thickness - self.beam_height

    @property
    def knee_clearance_width(self) -> float:
        return self.width - 2.0 * self.thickness

    @property
    def knee_clearance_depth(self) -> float:
        return self.depth - self.thickness

    @property
    def required_cable_holes(self) -> int:
        return required_cable_holes(self.width) if self.structure in DESK_STRUCTURES else 0

    @property
    def required_modules(self) -> int:
        return required_screen_modules(self.screen_width) if self.screen_width > 0 else 0

    @property
    def door_height(self) -> float:
        doors = [part for part in self.parts if part.key == "door"]
        return max((part.width for part in doors), default=0.0)

    @property
    def door_count(self) -> int:
        return sum(part.quantity for part in self.parts if part.key == "door")

    @property
    def required_hinges(self) -> int:
        return required_hinges(self.door_height)

    @property
    def shelf_capacity_kg(self) -> float:
        if self.structure != "cabinet":
            return 0.0
        return shelf_capacity(self.material.kind, self.thickness)

    @property
    def cabinet_capacity_kg(self) -> float:
        return self.shelf_count * self.shelf_capacity_kg

    @property
    def hardware(self) -> dict[str, int]:
        return {
            "hinge": self.hinge_count * self.door_count,
            "slide": self.drawer_count,
            "lock": 1 if self.structure == "cabinet" else 0,
            "cable_box": self.cable_hole_count,
            "bracket": 2 if self.category == "training_table" else 0,
            "lift": 1 if self.category == "height_adjustable_desk" else 0,
        }

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "structure": self.structure,
            "quantity": self.quantity,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.thickness),
            "finish": self.finish,
            "fire_rating": self.fire_rating,
            "width_mm": _round(self.width),
            "depth_mm": _round(self.depth),
            "height_mm": _round(self.height),
            "board_area_m2": _round(self.board_area_m2, 6),
            "steel_area_m2": _round(self.steel_area_m2, 6),
            "steel_weight_kg": _round(self.steel_weight_kg, 4),
            "fabric_area_m2": _round(self.fabric_area_m2, 6),
            "aluminum_length_m": _round(self.aluminum_length_m, 4),
            "flat_area_m2": _round(self.flat_area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "edge_band_length_mm": _round(self.edge_band_length_mm),
            "bend_length_mm": _round(self.bend_length_mm),
            "cut_length_mm": _round(self.cut_length_mm),
            "paint_area_m2": _round(self.paint_area_m2, 6),
            "hole_count": self.hole_count,
            "knee_clearance_height_mm": _round(self.knee_clearance_height),
            "knee_clearance_width_mm": _round(self.knee_clearance_width),
            "knee_clearance_depth_mm": _round(self.knee_clearance_depth),
            "required_cable_holes": self.required_cable_holes,
            "cable_hole_count": self.cable_hole_count,
            "cable_hole_diameter_mm": _round(self.cable_hole_diameter),
            "cable_hole_edge_margin_mm": _round(self.cable_hole_edge_margin),
            "screen_width_mm": _round(self.screen_width),
            "screen_height_mm": _round(self.screen_height),
            "module_width_mm": _round(self.module_width),
            "module_count": self.module_count,
            "required_modules": self.required_modules,
            "shelf_count": self.shelf_count,
            "shelf_load_kg": _round(self.shelf_load_kg),
            "shelf_capacity_kg": _round(self.shelf_capacity_kg),
            "cabinet_capacity_kg": _round(self.cabinet_capacity_kg),
            "open_drawers": self.open_drawers,
            "counterweight_kg": _round(self.counterweight_kg),
            "system_hole_spacing_mm": _round(self.system_hole_spacing),
            "system_hole_offset_mm": _round(self.system_hole_offset),
            "system_hole_diameter_mm": _round(self.system_hole_diameter),
            "hinge_count": self.hinge_count,
            "required_hinges": self.required_hinges,
            "drawer_count": self.drawer_count,
            "drawer_depth_mm": _round(self.drawer_depth),
            "slide_length_mm": _round(self.slide_length),
            "door_height_mm": _round(self.door_height),
            "corner_radius_mm": _round(self.corner_radius),
            "lift_stroke_mm": _round(self.lift_stroke),
            "lift_min_height_mm": _round(self.lift_min_height),
            "lift_max_height_mm": _round(self.lift_max_height),
            "lift_speed_mm_per_s": _round(self.lift_speed),
            "lift_load_kg": _round(self.lift_load),
            "hardware": self.hardware,
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
            "holes": [hole.to_dict() for hole in self.holes],
        }


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属部件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )
