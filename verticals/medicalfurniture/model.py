"""医疗家具垂直的领域模型：多材料下料部件、池体开孔、五金孔位、人机高度与承载。

一个单件在 ``process`` 里只展开一次：柜体板件（顶/底板、侧板、背板、层板、门板、抽屉面板）、
台面与挡水、护士站高位台面、洗手池柜的不锈钢池体、被服柜的通风百叶孔、候诊台的座椅板与
铝型材支架各自记住材料编号；每块部件按材料与板厚算出面积与重量，不锈钢件按边累加折弯与
焊接长度。排版、报价、DXF、Word 与校验都读这一份部件数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from core.fab.cost import money

# 材料大类：抗菌防火板、304 不锈钢、人造石按张下料，铝合金型材按米。
KINDS = ("antibacterial", "ss304", "solid_surface", "aluminum")
SHEET_KINDS = ("antibacterial", "ss304", "solid_surface")
BOARD_KINDS = ("antibacterial",)
BODY_KINDS = ("antibacterial", "ss304")
TOP_KINDS = ("solid_surface", "ss304")
FINISHES = ("antibacterial", "brushed", "polished", "matte", "anodized")
DISINFECTANTS = ("alcohol", "chlorine")

# kg/m³
DENSITY = {
    "antibacterial": 720.0,
    "ss304": 7930.0,
    "solid_surface": 2100.0,
    "aluminum": 2700.0,
}

# 材料大类 → 防火等级（抗菌板 B1、304 不锈钢 A1、人造石 A2、铝合金 A2）。
FIRE_RATING_BY_KIND = {
    "antibacterial": "B1",
    "ss304": "A1",
    "solid_surface": "A2",
    "aluminum": "A2",
}
FIRE_RANK = {"C": 0, "B2": 1, "B1": 2, "A2": 3, "A1": 4}

# 常备规格：抗菌板 18/25 mm，304 不锈钢 1.0/1.2/1.5 mm，人造石 12/20 mm。
ALLOWED_THICKNESS = {
    "antibacterial": (18.0, 25.0),
    "ss304": (1.0, 1.2, 1.5),
    "solid_surface": (12.0, 20.0),
}

# 层板单层承载：材料与板厚 → kg。
SHELF_CAPACITY_KG: dict[str, dict[float, float]] = {
    "antibacterial": {18.0: 30.0, 25.0: 45.0},
    "ss304": {1.0: 35.0, 1.2: 45.0, 1.5: 60.0},
}

# 台面承载：人造石按厚度折算（kg/m²/mm），不锈钢台面按板厚查表（kg/m²）。
WORKTOP_LOAD_FACTOR = 17.0
WORKTOP_FIXED_CAPACITY: dict[str, dict[float, float]] = {
    "ss304": {1.0: 180.0, 1.2: 220.0, 1.5: 260.0},
}

# 品类 → 中文名、结构、是否带独立台面/池体/百叶/铝支架，以及门、抽屉、层板、座椅数量窗口。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "nurse_station": {
        "label": "护士站",
        "structure": "station",
        "worktop": True,
        "doors": (0, 0),
        "drawers": (0, 0),
        "shelves": (0, 0),
        "seats": (0, 0),
    },
    "treatment_cabinet": {
        "label": "治疗柜",
        "structure": "cabinet",
        "worktop": True,
        "doors": (1, 2),
        "drawers": (1, 3),
        "shelves": (1, 3),
        "seats": (0, 0),
    },
    "medicine_cabinet": {
        "label": "药品柜",
        "structure": "cabinet",
        "worktop": False,
        "doors": (2, 2),
        "drawers": (0, 0),
        "shelves": (3, 5),
        "seats": (0, 0),
    },
    "medical_record_cabinet": {
        "label": "病历柜",
        "structure": "cabinet",
        "worktop": False,
        "doors": (0, 0),
        "drawers": (3, 6),
        "shelves": (0, 0),
        "seats": (0, 0),
    },
    "bedside_cabinet": {
        "label": "床头柜",
        "structure": "cabinet",
        "worktop": True,
        "doors": (1, 1),
        "drawers": (1, 1),
        "shelves": (0, 1),
        "seats": (0, 0),
    },
    "scrub_sink_cabinet": {
        "label": "医用洗手池柜",
        "structure": "sink_cabinet",
        "worktop": True,
        "doors": (1, 2),
        "drawers": (0, 0),
        "shelves": (0, 1),
        "seats": (0, 0),
        "basin": True,
    },
    "lab_bench": {
        "label": "检验台",
        "structure": "bench",
        "worktop": True,
        "doors": (0, 0),
        "drawers": (0, 0),
        "shelves": (1, 2),
        "seats": (0, 0),
    },
    "soiled_utility_cabinet": {
        "label": "污物柜",
        "structure": "cabinet",
        "worktop": False,
        "doors": (1, 2),
        "drawers": (0, 0),
        "shelves": (1, 2),
        "seats": (0, 0),
        "pedal": True,
    },
    "linen_cabinet": {
        "label": "被服柜",
        "structure": "cabinet",
        "worktop": False,
        "doors": (2, 2),
        "drawers": (0, 0),
        "shelves": (3, 4),
        "seats": (0, 0),
        "vent": True,
    },
    "waiting_bench": {
        "label": "候诊台",
        "structure": "seat_bench",
        "worktop": False,
        "doors": (0, 0),
        "drawers": (0, 0),
        "shelves": (0, 0),
        "seats": (2, 4),
        "frame": True,
    },
}

STRUCTURES = ("cabinet", "station", "bench", "sink_cabinet", "seat_bench")
EDGE_SIDES = ("top", "bottom", "left", "right")

DEFAULT_PLINTH = 100.0
DRAWER_FACE_HEIGHT = 150.0
SHELF_SETBACK = 30.0
COUNTER_DEPTH = 300.0  # 护士站高位台面进深
SEAT_GAP = 8.0
BACKREST_GAP = 30.0

HINGE_CUP_DIAMETER = 35.0
HINGE_CUP_X = 22.5
HINGE_INSET = 100.0
HANDLE_DIAMETER = 5.0
HANDLE_INSET = 40.0
HANDLE_PITCH = 128.0
SYSTEM_HOLE_DIAMETER = 5.0
SYSTEM_HOLE_INSET = 37.0
SYSTEM_HOLE_STEP = 32.0
MOUNT_HOLE_DIAMETER = 8.0
MOUNT_HOLE_INSET = 40.0
FAUCET_GAP = 40.0
VENT_MARGIN = 120.0
VENT_ROW_PITCH_FACTOR = 2.0

HINGE_BANDS: tuple[tuple[float, int], ...] = ((900.0, 2), (1600.0, 3), (1.0e9, 4))


class DesignError(ValueError):
    """设计无法分解为可加工的医疗家具。"""


def required_hinges(door_height_mm: float) -> int:
    """铰链数按门高分档：≤900 mm 两铰、≤1600 mm 三铰、更高四铰；没有门时为 0。"""
    if door_height_mm <= 0:
        return 0
    for limit, count in HINGE_BANDS:
        if door_height_mm <= limit + 1e-9:
            return count
    return HINGE_BANDS[-1][1]


def shelf_capacity(kind: str, thickness: float) -> float:
    """按材料大类与板厚查单层承载（kg），未知组合返回 0。"""
    table = SHELF_CAPACITY_KG.get(kind, {})
    for key, value in table.items():
        if abs(float(key) - float(thickness)) <= 1e-6:
            return float(value)
    return 0.0


def worktop_capacity(kind: str, thickness: float) -> float:
    """台面承载（kg/m²）：人造石按厚度折算，不锈钢台面按板厚查表。"""
    if kind == "solid_surface":
        return float(thickness) * WORKTOP_LOAD_FACTOR
    table = WORKTOP_FIXED_CAPACITY.get(kind, {})
    for key, value in table.items():
        if abs(float(key) - float(thickness)) <= 1e-6:
            return float(value)
    return 0.0


def utility_hole_positions(
    count: int,
    diameter: float,
    edge_margin: float,
    spacing: float,
    part_length: float,
    part_width: float,
) -> list[tuple[float, float]]:
    """水电孔：沿台面长度均布，孔心距后沿 = 边距 + 半径。"""
    if count <= 0:
        return []
    radius = diameter / 2.0
    first = (part_length - (count - 1) * spacing) / 2.0
    y = part_width - (edge_margin + radius)
    return [(first + index * spacing, y) for index in range(count)]


def hinge_hole_positions(door_height: float, count: int) -> list[float]:
    """铰链杯孔沿门高的纵向位置。"""
    if count <= 0:
        return []
    if count == 1:
        return [door_height / 2.0]
    step = (door_height - 2.0 * HINGE_INSET) / (count - 1)
    return [HINGE_INSET + step * index for index in range(count)]


def vent_hole_positions(count: int, diameter: float, part_length: float, part_width: float) -> list[tuple[float, float]]:
    """通风百叶孔：门板上部两排，行距 2 倍孔径。"""
    if count <= 0:
        return []
    radius = diameter / 2.0
    columns = max(1, math.ceil(count / 2.0))
    pitch = VENT_ROW_PITCH_FACTOR * diameter
    positions: list[tuple[float, float]] = []
    for index in range(count):
        row, column = divmod(index, columns)
        x = part_length * (column + 0.5) / columns
        y = part_width - VENT_MARGIN - radius - row * pitch
        positions.append((x, y))
    return positions


def hole_edge_distance(hole: "Hole", part: "Part") -> float:
    """孔到所属部件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def opening_edge_distance(opening: "Opening", part: "Part") -> float:
    """矩形开孔到所属部件四条边的最近净距。"""
    return min(
        opening.x,
        part.length - (opening.x + opening.width),
        opening.y,
        part.width - (opening.y + opening.height),
    )


def hole_center_distance(first: "Hole", second: "Hole") -> float:
    return math.hypot(first.x - second.x, first.y - second.y)


def hole_opening_gap(hole: "Hole", opening: "Opening") -> float:
    """孔与矩形开孔之间的净距（负数表示重叠）。"""
    dx = max(opening.x - hole.x, hole.x - (opening.x + opening.width), 0.0)
    dy = max(opening.y - hole.y, hole.y - (opening.y + opening.height), 0.0)
    return math.hypot(dx, dy) - hole.radius


def fits_sheet(length: float, width: float, sheet_length: float, sheet_width: float) -> bool:
    """部件能否放进板材（允许旋转 90°）。"""
    if length <= 0 or width <= 0:
        return False
    direct = length <= sheet_length + 1e-6 and width <= sheet_width + 1e-6
    rotated = width <= sheet_length + 1e-6 and length <= sheet_width + 1e-6
    return direct or rotated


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
    antibacterial_rate: float | None = None
    disinfectants: tuple[str, ...] = ()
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
        rate = raw.get("antibacterial_rate")
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            kind=kind,
            thickness=float(raw.get("thickness", 0.0)),
            sheet_length=float(sheet.get("length", 0.0)),
            sheet_width=float(sheet.get("width", 0.0)),
            price_per_m2=float(raw.get("price_per_m2", 0.0)),
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 0.0))),
            finish=str(raw["finish"]),
            fire_rating=str(raw.get("fire_rating") or FIRE_RATING_BY_KIND.get(kind, "")),
            antibacterial_rate=None if rate is None else float(rate),
            disinfectants=tuple(str(value) for value in raw.get("disinfectants") or ()),
            price_per_m=float(raw.get("price_per_m", 0.0)),
            mass_per_m=float(raw.get("mass_per_m", 0.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "thickness_mm": money(self.thickness, 3),
            "finish": self.finish,
            "fire_rating": self.fire_rating,
            "price_per_m2": money(self.price_per_m2, 2),
            "density_kg_m3": money(self.density, 1),
            "price_per_m": money(self.price_per_m, 2),
            "mass_per_m": money(self.mass_per_m, 3),
        }
        if self.antibacterial_rate is not None:
            data["antibacterial_rate"] = money(self.antibacterial_rate, 2)
        if self.disinfectants:
            data["disinfectants"] = list(self.disinfectants)
        return data


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的类型未知：{material.kind}")
        if material.finish not in FINISHES:
            raise DesignError(f"材料 {material.id} 的表面处理未知：{material.finish}")
        if material.fire_rating not in FIRE_RANK:
            raise DesignError(f"材料 {material.id} 的防火等级未知：{material.fire_rating}")
        if material.sheeted:
            allowed = ALLOWED_THICKNESS[material.kind]
            if not any(abs(material.thickness - value) <= 1e-6 for value in allowed):
                raise DesignError(
                    f"材料 {material.id} 的板厚 {material.thickness:g} mm 不是 {material.kind} 的常备规格"
                    f"（{'/'.join(f'{value:g}' for value in allowed)} mm）"
                )
            if material.sheet_length <= 0 or material.sheet_width <= 0:
                raise DesignError(f"材料 {material.id} 缺少板材规格（{material.kind} 需按张下料）")
            if material.price_per_m2 <= 0 or material.density <= 0:
                raise DesignError(f"材料 {material.id} 的面积单价与密度必须为正")
        else:
            if material.price_per_m <= 0 or material.mass_per_m <= 0:
                raise DesignError(f"型材 {material.id} 需要正的每米单价与每米重量")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一块下料部件。``quantity`` 是该单件需要的片数，长宽是单片尺寸。

    封边边、折弯边与焊接边按边向声明，长度由部件尺寸决定：``top``/``bottom`` 边取长度，
    ``left``/``right`` 边取宽度。板件上的孔按单片坐标声明，片数大于 1 时每片相同。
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
    bend_sides: tuple[str, ...] = ()
    weld_sides: tuple[str, ...] = ()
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

    @property
    def weld_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.weld_sides) * self.quantity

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
            "edge_band_sides": list(self.edge_band_sides),
            "bend_sides": list(self.bend_sides),
            "weld_sides": list(self.weld_sides),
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
            "x_mm": money(self.x, 3),
            "y_mm": money(self.y, 3),
            "diameter_mm": money(self.diameter, 3),
            "kind": self.kind,
        }


@dataclass(frozen=True)
class Opening:
    """部件上的矩形开孔（洗手池池体开孔）。"""

    id: str
    part_id: str
    x: float
    y: float
    width: float
    height: float
    kind: str

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "part_id": self.part_id,
            "x_mm": money(self.x, 3),
            "y_mm": money(self.y, 3),
            "width_mm": money(self.width, 3),
            "height_mm": money(self.height, 3),
            "kind": self.kind,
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
    body: Material
    worktop: Material | None
    basin: Material | None
    frame: Material | None
    materials: tuple[Material, ...]
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    openings: tuple[Opening, ...]
    shelf_count: int
    door_count: int
    drawer_count: int
    seat_count: int
    plinth_height: float
    counter_height: float
    worktop_height: float
    seat_height: float
    backsplash_height: float
    door_gap: float
    drawer_gap: float
    hinges_per_door: int
    corner_radius: float
    foot_pedal: bool
    sealed: bool
    utility_hole_count: int
    utility_hole_diameter: float
    utility_hole_edge_margin: float
    utility_hole_spacing: float
    sink_cutout_width: float
    sink_cutout_depth: float
    sink_edge_margin: float
    sink_bowl_depth: float
    faucet_hole_diameter: float
    vent_hole_count: int
    vent_hole_diameter: float
    shelf_load_kg: float
    cabinet_load_kg: float
    worktop_load_kg_m2: float
    frame_length_mm: float

    # ---- 基础属性 -------------------------------------------------------
    @property
    def thickness(self) -> float:
        return self.body.thickness

    @property
    def kind(self) -> str:
        return self.body.kind

    @property
    def finish(self) -> str:
        return self.body.finish

    @property
    def fire_rating(self) -> str:
        return self.body.fire_rating

    def material_of(self, material_id: str) -> Material | None:
        return next((material for material in self.materials if material.id == material_id), None)

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    def parts_of(self, *kinds: str) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.kind in kinds)

    @property
    def sheet_parts(self) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.nestable)

    @property
    def board_parts(self) -> tuple[Part, ...]:
        return self.parts_of(*BOARD_KINDS)

    @property
    def steel_parts(self) -> tuple[Part, ...]:
        return self.parts_of("ss304")

    @property
    def stone_parts(self) -> tuple[Part, ...]:
        return self.parts_of("solid_surface")

    # ---- 面积与重量 -----------------------------------------------------
    @property
    def board_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.board_parts)

    @property
    def steel_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.steel_parts)

    @property
    def stone_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.stone_parts)

    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.sheet_parts)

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
    def stone_weight_kg(self) -> float:
        return self._weight_of(self.stone_parts)

    @property
    def aluminum_length_m(self) -> float:
        return self.frame_length_mm / 1000.0 if self.frame is not None else 0.0

    @property
    def aluminum_weight_kg(self) -> float:
        if self.frame is None:
            return 0.0
        return self.aluminum_length_m * self.frame.mass_per_m

    @property
    def weight_kg(self) -> float:
        return self.board_weight_kg + self.steel_weight_kg + self.stone_weight_kg + self.aluminum_weight_kg

    # ---- 工艺长度 -------------------------------------------------------
    @property
    def cut_length_mm(self) -> float:
        return sum(part.perimeter_mm for part in self.parts) + self.frame_length_mm

    @property
    def edge_band_length_mm(self) -> float:
        return sum(part.edge_band_length_mm for part in self.parts)

    @property
    def bend_length_mm(self) -> float:
        return sum(part.bend_length_mm for part in self.parts)

    @property
    def weld_length_mm(self) -> float:
        return sum(part.weld_length_mm for part in self.parts)

    @property
    def hole_count(self) -> int:
        return len(self.holes)

    # ---- 人机、洁净与承载 -------------------------------------------------
    @property
    def door_part(self) -> Part | None:
        return self.part("door")

    @property
    def door_height_mm(self) -> float:
        door = self.door_part
        return door.width if door is not None else 0.0

    @property
    def door_width_mm(self) -> float:
        door = self.door_part
        return door.length if door is not None else 0.0

    @property
    def hinge_count(self) -> int:
        return self.hinges_per_door * self.door_count

    @property
    def required_hinges(self) -> int:
        return required_hinges(self.door_height_mm)

    @property
    def visible_gap_mm(self) -> float:
        gaps = []
        if self.door_count > 0:
            gaps.append(self.door_gap)
        if self.drawer_count > 0:
            gaps.append(self.drawer_gap)
        return max(gaps) if gaps else 0.0

    @property
    def shelf_capacity_kg(self) -> float:
        if self.shelf_count <= 0:
            return 0.0
        return shelf_capacity(self.body.kind, self.body.thickness)

    @property
    def cabinet_capacity_kg(self) -> float:
        return self.shelf_count * self.shelf_capacity_kg

    @property
    def worktop_capacity_kg_m2(self) -> float:
        if self.worktop is None:
            return 0.0
        return worktop_capacity(self.worktop.kind, self.worktop.thickness)

    @property
    def corner_panel(self) -> Material:
        return self.worktop if self.worktop is not None else self.body

    @property
    def corner_panel_thickness_mm(self) -> float:
        return self.corner_panel.thickness

    @property
    def utility_holes(self) -> tuple[Hole, ...]:
        return tuple(hole for hole in self.holes if hole.kind in ("utility", "faucet"))

    @property
    def faucet_holes(self) -> tuple[Hole, ...]:
        return tuple(hole for hole in self.holes if hole.kind == "faucet")

    @property
    def vent_holes(self) -> tuple[Hole, ...]:
        return tuple(hole for hole in self.holes if hole.kind == "vent")

    @property
    def vent_area_ratio(self) -> float:
        door = self.door_part
        if door is None or not self.vent_holes:
            return 0.0
        area = sum(math.pi * hole.radius**2 for hole in self.vent_holes)
        door_area = door.length * door.width
        return area / door_area if door_area else 0.0

    @property
    def sink_opening(self) -> Opening | None:
        return next((opening for opening in self.openings if opening.kind == "basin"), None)

    @property
    def sink_cutout_margin_mm(self) -> float:
        opening = self.sink_opening
        worktop = self.part("worktop")
        if opening is None or worktop is None:
            return 0.0
        return opening_edge_distance(opening, worktop)

    @property
    def sink_cutout_ratio(self) -> float:
        opening = self.sink_opening
        worktop = self.part("worktop")
        if opening is None or worktop is None or worktop.unit_area_m2 <= 0:
            return 0.0
        return opening.area_m2 / worktop.unit_area_m2

    @property
    def hardware(self) -> dict[str, int]:
        return {
            "hinge": self.hinge_count,
            "slide": self.drawer_count,
            "handle": self.door_count + self.drawer_count,
            "pedal": 1 if self.foot_pedal else 0,
            "faucet": len(self.faucet_holes),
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
            "body_material_id": self.body.id,
            "body_kind": self.body.kind,
            "body_thickness_mm": money(self.body.thickness, 3),
            "fire_rating": self.body.fire_rating,
            "worktop_material_id": self.worktop.id if self.worktop is not None else None,
            "worktop_kind": self.worktop.kind if self.worktop is not None else None,
            "worktop_thickness_mm": money(self.worktop.thickness, 3) if self.worktop is not None else None,
            "basin_material_id": self.basin.id if self.basin is not None else None,
            "frame_material_id": self.frame.id if self.frame is not None else None,
            "materials": [material.to_dict() for material in self.materials],
            "parts": [part.to_dict() for part in self.parts],
            "openings": [opening.to_dict() for opening in self.openings],
            "holes": [hole.to_dict() for hole in self.holes],
            "board_area_m2": money(self.board_area_m2, 6),
            "steel_area_m2": money(self.steel_area_m2, 6),
            "stone_area_m2": money(self.stone_area_m2, 6),
            "steel_weight_kg": money(self.steel_weight_kg, 4),
            "aluminum_length_m": money(self.aluminum_length_m, 4),
            "aluminum_weight_kg": money(self.aluminum_weight_kg, 4),
            "flat_area_m2": money(self.flat_area_m2, 6),
            "weight_kg": money(self.weight_kg, 4),
            "edge_band_length_mm": money(self.edge_band_length_mm, 3),
            "bend_length_mm": money(self.bend_length_mm, 3),
            "weld_length_mm": money(self.weld_length_mm, 3),
            "cut_length_mm": money(self.cut_length_mm, 3),
            "hole_count": self.hole_count,
            "shelf_count": self.shelf_count,
            "door_count": self.door_count,
            "drawer_count": self.drawer_count,
            "seat_count": self.seat_count,
            "door_gap_mm": money(self.door_gap, 3),
            "drawer_gap_mm": money(self.drawer_gap, 3),
            "visible_gap_mm": money(self.visible_gap_mm, 3),
            "door_width_mm": money(self.door_width_mm, 3),
            "door_height_mm": money(self.door_height_mm, 3),
            "hinge_count": self.hinge_count,
            "required_hinges": self.required_hinges,
            "shelf_load_kg": money(self.shelf_load_kg, 3),
            "shelf_capacity_kg": money(self.shelf_capacity_kg, 3),
            "cabinet_load_kg": money(self.cabinet_load_kg, 3),
            "cabinet_capacity_kg": money(self.cabinet_capacity_kg, 3),
            "worktop_load_kg_m2": money(self.worktop_load_kg_m2, 3),
            "worktop_capacity_kg_m2": money(self.worktop_capacity_kg_m2, 3),
            "plinth_height_mm": money(self.plinth_height, 3),
            "counter_height_mm": money(self.counter_height, 3),
            "worktop_height_mm": money(self.worktop_height, 3),
            "seat_height_mm": money(self.seat_height, 3),
            "backsplash_height_mm": money(self.backsplash_height, 3),
            "corner_radius_mm": money(self.corner_radius, 3),
            "corner_panel_thickness_mm": money(self.corner_panel_thickness_mm, 3),
            "utility_hole_count": self.utility_hole_count,
            "utility_hole_diameter_mm": money(self.utility_hole_diameter, 3),
            "utility_hole_edge_margin_mm": money(self.utility_hole_edge_margin, 3),
            "utility_hole_spacing_mm": money(self.utility_hole_spacing, 3),
            "sink_cutout_width_mm": money(self.sink_cutout_width, 3),
            "sink_cutout_depth_mm": money(self.sink_cutout_depth, 3),
            "sink_cutout_margin_mm": money(self.sink_cutout_margin_mm, 3),
            "sink_cutout_ratio": money(self.sink_cutout_ratio, 4),
            "sink_bowl_depth_mm": money(self.sink_bowl_depth, 3),
            "faucet_hole_diameter_mm": money(self.faucet_hole_diameter, 3),
            "vent_hole_count": self.vent_hole_count,
            "vent_hole_diameter_mm": money(self.vent_hole_diameter, 3),
            "vent_area_ratio": money(self.vent_area_ratio, 5),
            "foot_pedal": self.foot_pedal,
            "sealed": self.sealed,
            "hardware": self.hardware,
            "part_count": len(self.parts),
        }
        return {key: value for key, value in data.items() if value is not None}
