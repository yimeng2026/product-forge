"""养老家具垂直的领域模型：多材料下料部件、适老安全参数、扶手力学与柜体承载。

一个单件在 ``process`` 里只展开一次：柜体板件（顶/底板、侧板、背板、层板、门板、抽屉面板）、
台面（人造石或环保板）、挡水、铝合金踢脚条与扶手（扶手杆 + 立柱）各自记住材料；板材重量按
面积 × 板厚 × 密度，铝合金按米计；层板承载按材料与板厚查表，扶手按简支梁算挠度。
排版、报价、DXF、Word 与校验都读这一份部件数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from core.fab.cost import money

# 材料大类：板材与台面按张下料，铝合金型材按米。
KINDS = ("eco_board", "moisture_board", "solid_surface", "aluminum")
SHEET_KINDS = ("eco_board", "moisture_board", "solid_surface")
BOARD_KINDS = ("eco_board", "moisture_board")
STONE_KINDS = ("solid_surface",)
FINISHES = ("melamine", "hpl", "polished", "anodized")
FINISH_BY_KIND: dict[str, tuple[str, ...]] = {
    "eco_board": ("melamine", "hpl"),
    "moisture_board": ("melamine", "hpl"),
    "solid_surface": ("polished",),
    "aluminum": ("anodized",),
}

# 适老家具只接受 E0 级板材；人造石与铝合金不涉及甲醛释放等级。
BOARD_EMISSION_GRADE = "E0"
EMISSION_GRADES = ("E0", "E1", "none")

# kg/m³
DENSITY = {
    "eco_board": 700.0,
    "moisture_board": 760.0,
    "solid_surface": 2100.0,
    "aluminum": 2700.0,
}

# 常备厚度：板材 18/25 mm，人造石 12/20 mm，型材壁厚见 HANDRAIL_TUBES。
ALLOWED_THICKNESS = {
    "eco_board": (18.0, 25.0),
    "moisture_board": (18.0, 25.0),
    "solid_surface": (12.0, 20.0),
}

# 层板承载：材料 → 板厚 → 单层承载（kg）。
SHELF_CAPACITY_KG: dict[str, dict[float, float]] = {
    "eco_board": {18.0: 25.0, 25.0: 40.0},
    "moisture_board": {18.0: 30.0, 25.0: 45.0},
}

# 铝合金扶手型材：外径 → 壁厚（mm）。惯性矩与每米重量由外径与壁厚算出。
HANDRAIL_TUBES: dict[float, float] = {30.0: 4.0, 32.0: 4.5, 35.0: 5.0, 38.0: 5.0, 40.0: 5.0}
ALUMINUM_E = 69000.0  # N/mm²
HANDRAIL_POINT_LOAD_N = 981.0  # 100 kg 集中力
DEFLECTION_DIVISOR = 200.0  # 挠度限值 L/200

# 铝合金踢脚条截面（mm）。
KICK_PROFILE_WIDTH = 100.0
KICK_PROFILE_THICKNESS = 2.0

# 品类 → 中文名、结构、台面要求、是否必须配扶手、是否涉水、是否走线。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "senior_wardrobe": {"label": "适老衣柜", "structure": "carcass", "top": "none", "handrail": False, "rail_mount": "none", "wet": False, "cable": False},
    "bedside_cabinet": {"label": "床头柜", "structure": "carcass", "top": "board", "handrail": False, "rail_mount": "none", "wet": False, "cable": False},
    "dining_table": {"label": "餐桌", "structure": "table", "top": "board", "handrail": False, "rail_mount": "none", "wet": False, "cable": False},
    "bathroom_cabinet": {"label": "浴室柜", "structure": "carcass", "top": "stone", "handrail": True, "rail_mount": "wall", "wet": True, "cable": False},
    "storage_cabinet": {"label": "储物柜", "structure": "carcass", "top": "none", "handrail": False, "rail_mount": "none", "wet": False, "cable": False},
    "tv_cabinet": {"label": "电视柜", "structure": "carcass", "top": "board", "handrail": False, "rail_mount": "none", "wet": False, "cable": False},
    "console": {"label": "玄关柜", "structure": "carcass", "top": "board", "handrail": False, "rail_mount": "none", "wet": False, "cable": False},
    "nursing_station": {"label": "护理台", "structure": "carcass", "top": "any", "handrail": False, "rail_mount": "none", "wet": False, "cable": True},
    "bathing_cabinet": {"label": "助浴柜", "structure": "carcass", "top": "stone", "handrail": True, "rail_mount": "wall", "wet": True, "cable": False},
    "handrail_cabinet": {"label": "扶手柜", "structure": "carcass", "top": "board", "handrail": True, "rail_mount": "post", "wet": False, "cable": False},
}

HANDLE_TYPES = ("d_handle", "bar", "knob", "none")

# 结构常量（mm）。
PLINTH_HEIGHT = 100.0
LEG_WIDTH = 60.0
SHELF_SETBACK = 30.0
TOP_OVERHANG = 20.0
DRAWER_FACE_HEIGHT = 150.0
BASIN_LENGTH_RATIO = 0.6
BASIN_DEPTH_RATIO = 0.55
CABLE_HOLE_MARGIN = 80.0
HANDLE_EDGE_OFFSET = 45.0
HANDLE_HOLE_INSET = 16.0
HANDLE_HOLE_DIAMETER = 5.0
HINGE_HOLE_DIAMETER = 35.0
HINGE_HOLE_X = 22.5
HINGE_HOLE_INSET = 120.0

# 五金：铰链数按门高分档（≤900 mm 两铰、>900 mm 三铰）。
HINGE_TALL_DOOR_MM = 900.0
HINGES_LOW_DOOR = 2
HINGES_TALL_DOOR = 3

EDGE_SIDES = ("left", "right", "top", "bottom")
ALL_SIDES = EDGE_SIDES


class DesignError(ValueError):
    """设计无法分解为可加工的下料部件与五金。"""


def tube_area_mm2(diameter: float, wall: float) -> float:
    """圆管截面积：外径与壁厚算出。"""
    inner = diameter - 2.0 * wall
    if inner <= 0:
        raise DesignError(f"扶手型材壁厚 {wall:g} mm 超过外径 {diameter:g} mm 的一半")
    return math.pi * (diameter**2 - inner**2) / 4.0


def tube_inertia_mm4(diameter: float, wall: float) -> float:
    """圆管截面惯性矩 I = π(D⁴ − d⁴)/64。"""
    inner = diameter - 2.0 * wall
    if inner <= 0:
        raise DesignError(f"扶手型材壁厚 {wall:g} mm 超过外径 {diameter:g} mm 的一半")
    return math.pi * (diameter**4 - inner**4) / 64.0


def tube_mass_per_m(diameter: float, wall: float) -> float:
    """圆管每米重量（kg/m）：截面积 × 铝合金密度。"""
    return tube_area_mm2(diameter, wall) * 1e-6 * DENSITY["aluminum"]


def kick_mass_per_m() -> float:
    """铝合金踢脚条每米重量（kg/m）。"""
    return KICK_PROFILE_WIDTH * KICK_PROFILE_THICKNESS * 1e-6 * DENSITY["aluminum"]


def shelf_capacity(kind: str, thickness: float) -> float:
    """按材料大类与板厚折算单层承载（kg），未知组合返回 0。"""
    table = SHELF_CAPACITY_KG.get(kind, {})
    for key, value in table.items():
        if abs(float(key) - float(thickness)) <= 1e-6:
            return float(value)
    return 0.0


def required_hinges(door_height_mm: float) -> int:
    """铰链数按门高：≤900 mm 两铰，>900 mm 三铰；没有门时为 0。"""
    if door_height_mm <= 0:
        return 0
    return HINGES_LOW_DOOR if door_height_mm <= HINGE_TALL_DOOR_MM + 1e-9 else HINGES_TALL_DOOR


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
    emission_grade: str
    price_per_m: float = 0.0

    @property
    def sheeted(self) -> bool:
        return self.kind in SHEET_KINDS

    @property
    def is_board(self) -> bool:
        return self.kind in BOARD_KINDS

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
            emission_grade=str(raw.get("emission_grade", "none")),
            price_per_m=float(raw.get("price_per_m", 0.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "thickness_mm": money(self.thickness, 3),
            "finish": self.finish,
            "emission_grade": self.emission_grade,
            "sheet_length_mm": money(self.sheet_length, 3),
            "sheet_width_mm": money(self.sheet_width, 3),
            "price_per_m2": money(self.price_per_m2, 2),
            "price_per_m": money(self.price_per_m, 2),
            "density_kg_m3": money(self.density, 1),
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
        if material.finish not in FINISH_BY_KIND[material.kind]:
            raise DesignError(f"材料 {material.id} 的表面处理 {material.finish} 与类型 {material.kind} 不兼容")
        if material.emission_grade not in EMISSION_GRADES:
            raise DesignError(f"材料 {material.id} 的释放等级未知：{material.emission_grade}")
        if material.is_board and material.emission_grade != BOARD_EMISSION_GRADE:
            raise DesignError(f"板材 {material.id} 必须是 {BOARD_EMISSION_GRADE} 级，收到 {material.emission_grade}")
        if material.sheeted:
            if material.sheet_length <= 0 or material.sheet_width <= 0:
                raise DesignError(f"材料 {material.id} 缺少板材规格（{material.kind} 需按张下料）")
            if material.price_per_m2 <= 0:
                raise DesignError(f"材料 {material.id} 缺少每平方米单价")
        else:
            if material.price_per_m <= 0:
                raise DesignError(f"型材 {material.id} 缺少每米单价")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一块下料部件。``quantity`` 是该单件需要的片数，长宽是单片尺寸。

    板材与台面按面积计价并参与排版；铝合金型材（扶手杆、立柱、踢脚条）按米计价，
    ``mass_per_m`` 来自型材表，面积记 0，不进板材排版。
    """

    id: str
    key: str
    role: str
    material_id: str
    kind: str
    length: float
    width: float
    quantity: int = 1
    edge_band_sides: tuple[str, ...] = ()
    exposed: bool = False
    mass_per_m: float = 0.0

    @property
    def nestable(self) -> bool:
        return self.kind in SHEET_KINDS

    @property
    def unit_area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0 if self.nestable else 0.0

    @property
    def area_m2(self) -> float:
        return self.unit_area_m2 * self.quantity

    @property
    def length_m(self) -> float:
        return self.length / 1000.0 * self.quantity

    @property
    def unit_perimeter_mm(self) -> float:
        return 2.0 * (self.length + self.width)

    @property
    def perimeter_mm(self) -> float:
        return self.unit_perimeter_mm * self.quantity if self.nestable else 0.0

    def side_length(self, side: str) -> float:
        return self.length if side in ("top", "bottom") else self.width

    @property
    def edge_band_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.edge_band_sides) * self.quantity

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "material_id": self.material_id,
            "kind": self.kind,
            "length_mm": money(self.length, 3),
            "width_mm": money(self.width, 3),
            "quantity": self.quantity,
            "area_m2": money(self.area_m2, 6),
            "mass_per_m": money(self.mass_per_m, 4),
            "edge_band_sides": list(self.edge_band_sides),
            "exposed": self.exposed,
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
            "x_mm": money(self.x, 3),
            "y_mm": money(self.y, 3),
            "diameter_mm": money(self.diameter, 3),
            "kind": self.kind,
        }


@dataclass(frozen=True)
class Opening:
    """台面上的矩形开孔（台盆口）。画在 DXF 的 CUT 层。"""

    id: str
    part_id: str
    x: float
    y: float
    length: float
    width: float
    kind: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "part_id": self.part_id,
            "x_mm": money(self.x, 3),
            "y_mm": money(self.y, 3),
            "length_mm": money(self.length, 3),
            "width_mm": money(self.width, 3),
            "kind": self.kind,
        }


@dataclass(frozen=True)
class Handrail:
    """铝合金扶手：杆、立柱或支座、离墙间隙与简支梁挠度。"""

    height: float
    diameter: float
    wall: float
    wall_gap: float
    support_count: int
    continuous: bool
    rated_load_kn: float
    length: float
    post_length: float
    material_id: str
    mounted: str

    @property
    def span(self) -> float:
        return self.length / max(self.support_count - 1, 1)

    @property
    def inertia_mm4(self) -> float:
        return tube_inertia_mm4(self.diameter, self.wall)

    @property
    def mass_per_m(self) -> float:
        return tube_mass_per_m(self.diameter, self.wall)

    @property
    def bar_length_m(self) -> float:
        return self.length / 1000.0

    @property
    def post_length_m(self) -> float:
        return self.post_length / 1000.0 * self.support_count if self.mounted == "post" else 0.0

    @property
    def total_length_m(self) -> float:
        return self.bar_length_m + self.post_length_m

    @property
    def weight_kg(self) -> float:
        return self.total_length_m * self.mass_per_m

    @property
    def deflection_mm(self) -> float:
        """100 kg 集中力作用在跨中的简支梁挠度 FL³/(48EI)。"""
        return HANDRAIL_POINT_LOAD_N * self.span**3 / (48.0 * ALUMINUM_E * self.inertia_mm4)

    @property
    def deflection_limit_mm(self) -> float:
        return self.span / DEFLECTION_DIVISOR

    @property
    def allowable_load_kn(self) -> float:
        """按 L/200 反算的允许集中力（kN）。"""
        return (self.deflection_limit_mm * 48.0 * ALUMINUM_E * self.inertia_mm4 / self.span**3) / 1000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "height_mm": money(self.height, 3),
            "diameter_mm": money(self.diameter, 3),
            "wall_mm": money(self.wall, 3),
            "wall_gap_mm": money(self.wall_gap, 3),
            "support_count": self.support_count,
            "continuous": self.continuous,
            "rated_load_kn": money(self.rated_load_kn, 3),
            "mounted": self.mounted,
            "length_mm": money(self.length, 3),
            "post_length_mm": money(self.post_length, 3),
            "span_mm": money(self.span, 3),
            "inertia_mm4": money(self.inertia_mm4, 1),
            "mass_per_m": money(self.mass_per_m, 4),
            "weight_kg": money(self.weight_kg, 4),
            "deflection_mm": money(self.deflection_mm, 4),
            "deflection_limit_mm": money(self.deflection_limit_mm, 4),
            "allowable_load_kn": money(self.allowable_load_kn, 4),
        }


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    structure: str
    quantity: int
    width: float
    depth: float
    height: float
    material: Material
    materials: tuple[Material, ...]
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    openings: tuple[Opening, ...]
    floor_clearance: float
    plinth_recess: float
    base_height: float
    body_height: float
    inner_width: float
    top_thickness: float
    shelf_count: int
    shelf_load_kg: float
    door_count: int
    door_width: float
    door_height: float
    door_gap: float
    hinge_count: int
    drawer_count: int
    drawer_gap: float
    corner_radius: float
    top_front_radius: float
    handle_type: str
    handle_length: float
    opening_force: float
    top_joint_count: int
    backsplash_height: float
    drain_hole_diameter: float
    cable_hole_diameter: float
    apron_height: float
    leg_width: float
    handrail: Handrail | None = None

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
    def emission_grade(self) -> str:
        return self.material.emission_grade

    def material_of(self, material_id: str) -> Material | None:
        return next((material for material in self.materials if material.id == material_id), None)

    def parts_of(self, *kinds: str) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.kind in kinds)

    @property
    def sheet_parts(self) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.nestable)

    @property
    def board_parts(self) -> tuple[Part, ...]:
        return self.parts_of(*BOARD_KINDS)

    @property
    def stone_parts(self) -> tuple[Part, ...]:
        return self.parts_of(*STONE_KINDS)

    @property
    def aluminum_parts(self) -> tuple[Part, ...]:
        return self.parts_of("aluminum")

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    # ---- 面积与重量 -----------------------------------------------------
    def _area_of(self, parts: tuple[Part, ...]) -> float:
        return sum(part.area_m2 for part in parts)

    def _weight_of(self, parts: tuple[Part, ...]) -> float:
        total = 0.0
        for part in parts:
            material = self.material_of(part.material_id)
            if material is None or not part.nestable:
                continue
            total += part.area_m2 * (material.thickness / 1000.0) * material.density
        return total

    @property
    def eco_area_m2(self) -> float:
        return self._area_of(self.parts_of("eco_board"))

    @property
    def moisture_area_m2(self) -> float:
        return self._area_of(self.parts_of("moisture_board"))

    @property
    def stone_area_m2(self) -> float:
        return self._area_of(self.stone_parts)

    @property
    def flat_area_m2(self) -> float:
        return self._area_of(self.sheet_parts)

    @property
    def board_weight_kg(self) -> float:
        return self._weight_of(self.board_parts)

    @property
    def stone_weight_kg(self) -> float:
        return self._weight_of(self.stone_parts)

    @property
    def aluminum_length_m(self) -> float:
        return sum(part.length_m for part in self.aluminum_parts)

    @property
    def aluminum_weight_kg(self) -> float:
        return sum(part.length_m * part.mass_per_m for part in self.aluminum_parts)

    @property
    def weight_kg(self) -> float:
        return self.board_weight_kg + self.stone_weight_kg + self.aluminum_weight_kg

    # ---- 工艺长度 -------------------------------------------------------
    @property
    def cut_length_mm(self) -> float:
        return sum(part.perimeter_mm for part in self.parts)

    @property
    def edge_band_length_mm(self) -> float:
        return sum(part.edge_band_length_mm for part in self.parts)

    @property
    def hole_count(self) -> int:
        return len(self.holes)

    @property
    def opening_count(self) -> int:
        return len(self.openings)

    @property
    def part_count(self) -> int:
        return len(self.parts)

    @property
    def piece_count(self) -> int:
        return sum(part.quantity for part in self.parts)

    # ---- 适老与五金 -----------------------------------------------------
    @property
    def worktop_height(self) -> float:
        return self.height

    @property
    def knee_clearance(self) -> float:
        """桌下净高：台面高 − 台面厚 − 横撑高（仅餐桌）。"""
        if self.structure != "table":
            return 0.0
        return self.height - self.top_thickness - self.apron_height

    @property
    def shelf_capacity_kg(self) -> float:
        if self.structure != "carcass" or self.shelf_count <= 0:
            return 0.0
        return shelf_capacity(self.material.kind, self.thickness)

    @property
    def cabinet_capacity_kg(self) -> float:
        return self.shelf_count * self.shelf_capacity_kg

    @property
    def required_hinges(self) -> int:
        return required_hinges(self.door_height) if self.door_count > 0 else 0

    @property
    def hardware(self) -> dict[str, int]:
        return {
            "hinge": self.hinge_count * self.door_count,
            "slide": self.drawer_count,
            "handle": self.door_count + self.drawer_count if self.handle_type != "none" else 0,
            "bracket": self.handrail.support_count if self.handrail is not None else 0,
        }

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "structure": self.structure,
            "quantity": self.quantity,
            "width_mm": money(self.width, 3),
            "depth_mm": money(self.depth, 3),
            "height_mm": money(self.height, 3),
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": money(self.thickness, 3),
            "finish": self.finish,
            "emission_grade": self.emission_grade,
            "floor_clearance_mm": money(self.floor_clearance, 3),
            "plinth_recess_mm": money(self.plinth_recess, 3),
            "base_height_mm": money(self.base_height, 3),
            "body_height_mm": money(self.body_height, 3),
            "inner_width_mm": money(self.inner_width, 3),
            "top_thickness_mm": money(self.top_thickness, 3),
            "worktop_height_mm": money(self.worktop_height, 3),
            "knee_clearance_mm": money(self.knee_clearance, 3),
            "shelf_count": self.shelf_count,
            "shelf_load_kg": money(self.shelf_load_kg, 3),
            "shelf_capacity_kg": money(self.shelf_capacity_kg, 3),
            "cabinet_capacity_kg": money(self.cabinet_capacity_kg, 3),
            "door_count": self.door_count,
            "door_width_mm": money(self.door_width, 3),
            "door_height_mm": money(self.door_height, 3),
            "door_gap_mm": money(self.door_gap, 3),
            "hinge_count": self.hinge_count,
            "required_hinges": self.required_hinges,
            "drawer_count": self.drawer_count,
            "drawer_gap_mm": money(self.drawer_gap, 3),
            "corner_radius_mm": money(self.corner_radius, 3),
            "top_front_radius_mm": money(self.top_front_radius, 3),
            "handle_type": self.handle_type,
            "handle_length_mm": money(self.handle_length, 3),
            "opening_force_n": money(self.opening_force, 3),
            "top_joint_count": self.top_joint_count,
            "backsplash_height_mm": money(self.backsplash_height, 3),
            "drain_hole_diameter_mm": money(self.drain_hole_diameter, 3),
            "cable_hole_diameter_mm": money(self.cable_hole_diameter, 3),
            "apron_height_mm": money(self.apron_height, 3),
            "leg_width_mm": money(self.leg_width, 3),
            "eco_area_m2": money(self.eco_area_m2, 6),
            "moisture_area_m2": money(self.moisture_area_m2, 6),
            "stone_area_m2": money(self.stone_area_m2, 6),
            "flat_area_m2": money(self.flat_area_m2, 6),
            "board_weight_kg": money(self.board_weight_kg, 4),
            "stone_weight_kg": money(self.stone_weight_kg, 4),
            "aluminum_length_m": money(self.aluminum_length_m, 4),
            "aluminum_weight_kg": money(self.aluminum_weight_kg, 4),
            "weight_kg": money(self.weight_kg, 4),
            "cut_length_mm": money(self.cut_length_mm, 3),
            "edge_band_length_mm": money(self.edge_band_length_mm, 3),
            "hole_count": self.hole_count,
            "opening_count": self.opening_count,
            "hardware": self.hardware,
            "part_count": self.part_count,
            "piece_count": self.piece_count,
            "materials": [material.to_dict() for material in self.materials],
            "parts": [part.to_dict() for part in self.parts],
            "holes": [hole.to_dict() for hole in self.holes],
            "openings": [opening.to_dict() for opening in self.openings],
        }
        if self.handrail is not None:
            data["handrail"] = self.handrail.to_dict()
        return data


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属部件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def opening_edge_distance(opening: Opening, part: Part) -> float:
    """矩形开孔到所属部件四条边的最近净距。"""
    return min(
        opening.x,
        part.length - (opening.x + opening.length),
        opening.y,
        part.width - (opening.y + opening.width),
    )
