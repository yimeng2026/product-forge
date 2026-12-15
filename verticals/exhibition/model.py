"""展陈/展台垂直的领域模型：材料、拆装模块、连接件、结构与物理校核、单件。

一个展陈单件由 2–4 种材料构成：木结构板与亚克力提供面材（按面积），铝型材提供
立柱与横梁（按米），喷绘布提供画面（按面积），LED 模组提供灯箱光源（按颗）。
面材按 ``module_max_mm`` 拆成可运输的模块，每个模块同时是一条下料记录；立柱/横梁
的米数、连接件数量、灯箱功率、地台挠度都由这里的几何与物理公式算出。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("wood_board", "aluminum", "acrylic", "fabric", "led")
UNITS = ("m2", "m", "pcs")
KIND_UNIT = {"wood_board": "m2", "aluminum": "m", "acrylic": "m2", "fabric": "m2", "led": "pcs"}
SHEET_KINDS = ("wood_board", "acrylic")

RATINGS = ("A1", "A2", "B1", "B2", "B3", "none")
RATING_RANK = {"A1": 5, "A2": 4, "B1": 3, "B2": 2, "B3": 1, "none": 0}
# 材料防火等级映射表：木结构板 B1、铝型材 A2、亚克力 B1、喷绘布 B1。
FIRE_REQUIRED = {"wood_board": "B1", "aluminum": "A2", "acrylic": "B1", "fabric": "B1"}

DENSITY = {"wood_board": 700.0, "acrylic": 1190.0}
SHEET = {"wood_board": (2440.0, 1220.0), "acrylic": (2440.0, 1220.0)}
UNIT_WEIGHT = {"aluminum": 1.35, "fabric": 0.32, "led": 0.025}

PROFILE_SERIES = ("40", "80")
# 40×40×2 与 80×40×2 矩形管的截面惯性矩（mm⁴）。
PROFILE_INERTIA = {"40": 73365.0, "80": 389477.0}
ELASTIC_MODULUS = 70000.0  # N/mm²，6063-T5 铝型材

GRAVITY = 9.80665
LED_WATT = 1.2  # 每颗 LED 模组功率
HEAT_RATIO = 0.85  # 灯箱发热占输入功率的比例
HEAT_TRANSFER_W_M2K = 5.5  # 灯箱表面自然对流换热系数
VENT_W_PER_CM2 = 300.0  # 每 300 W 至少 1 cm² 通风断面
VENT_HOLE_DIAMETER = 20.0  # 散热孔直径 mm

CONNECTOR_SPACING_M = 1.2  # 每个连接件覆盖的型材长度
BALLAST_RATIO = 0.15  # 地脚配重不低于自重的 15%

STANDARD_GRID_MM = 3000.0
STANDARD_HEIGHT_MM = 2500.0
MODULE_MAX_MM = 1200.0
REUSE_CAM_LOCK = 20
REUSE_SCREW = 5

# 品类 → 中文名、结构类型、墙面数（标准展位三面围合、特装四面围合）。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "standard_booth": {"label": "标准展位", "structure": "booth", "walls": 3, "standard": True},
    "custom_booth": {"label": "特装展台", "structure": "booth", "walls": 4, "standard": False},
    "display_case": {"label": "展柜", "structure": "case"},
    "podium": {"label": "展台", "structure": "podium"},
    "backdrop": {"label": "背景墙", "structure": "wall"},
    "reception_desk": {"label": "接待台", "structure": "desk"},
    "shelving": {"label": "层架", "structure": "shelf"},
    "lightbox": {"label": "灯箱", "structure": "lightbox"},
    "platform": {"label": "地台", "structure": "platform"},
    "meeting_table": {"label": "洽谈桌", "structure": "table"},
}

STRUCTURES = tuple(sorted({str(spec["structure"]) for spec in CATEGORY_SPEC.values()}))
CONNECTIONS = ("cam_lock", "screw")


class DesignError(ValueError):
    """设计无法分解为可加工、可运输的展陈模块。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    kind: str
    unit: str
    fire_rating: str
    price_per_unit: float
    thickness: float = 0.0
    sheet_length: float = 0.0
    sheet_width: float = 0.0
    density: float = 0.0
    unit_weight_kg: float = 0.0

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    @property
    def weight_per_unit(self) -> float:
        """每计量单位的重量（kg）：面材按厚度与密度，型材/喷绘/灯珠按单位重量。"""
        if self.unit == "m2" and self.thickness > 0 and self.density > 0:
            return self.thickness / 1000.0 * self.density
        return self.unit_weight_kg

    def weight_for(self, quantity: float) -> float:
        return float(quantity) * self.weight_per_unit

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Material":
        sheet = raw.get("sheet") or {}
        kind = str(raw["kind"])
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            kind=kind,
            unit=str(raw["unit"]),
            fire_rating=str(raw["fire_rating"]),
            price_per_unit=float(raw["price_per_unit"]),
            thickness=float(raw.get("thickness", 0.0)),
            sheet_length=float(sheet.get("length", 0.0)),
            sheet_width=float(sheet.get("width", 0.0)),
            density=float(raw.get("density_kg_m3") or DENSITY.get(kind, 0.0)),
            unit_weight_kg=float(raw.get("unit_weight_kg", UNIT_WEIGHT.get(kind, 0.0))),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "unit": self.unit,
            "fire_rating": self.fire_rating,
            "price_per_unit": self.price_per_unit,
            "weight_per_unit": _round(self.weight_per_unit, 4),
        }
        if self.kind in SHEET_KINDS:
            data.update(
                {
                    "thickness_mm": _round(self.thickness),
                    "sheet_length_mm": _round(self.sheet_length),
                    "sheet_width_mm": _round(self.sheet_width),
                }
            )
        return data


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的种类未知：{material.kind}")
        if material.unit != KIND_UNIT[material.kind]:
            raise DesignError(f"材料 {material.id} 的计量单位应为 {KIND_UNIT[material.kind]}，收到 {material.unit}")
        if material.fire_rating not in RATINGS:
            raise DesignError(f"材料 {material.id} 的防火等级未知：{material.fire_rating}")
        if material.price_per_unit <= 0:
            raise DesignError(f"材料 {material.id} 的单价必须为正")
        if material.kind in SHEET_KINDS:
            if material.thickness <= 0:
                raise DesignError(f"材料 {material.id} 的板厚必须为正")
            if material.sheet_length <= 0 or material.sheet_width <= 0:
                raise DesignError(f"材料 {material.id} 的板材尺寸必须为正")
            if material.density <= 0:
                raise DesignError(f"材料 {material.id} 的密度必须为正")
        elif material.weight_per_unit <= 0:
            raise DesignError(f"材料 {material.id} 的单位重量必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


def materials_by_kind(materials: Mapping[str, Material]) -> dict[str, Material]:
    table: dict[str, Material] = {}
    for material in materials.values():
        table.setdefault(material.kind, material)
    return table


@dataclass(frozen=True)
class Part:
    """一块可拆装、可下料的面材模块。parent_* 是模块所属整板的原始尺寸。"""

    id: str
    key: str
    role: str
    material_id: str
    length: float
    width: float
    parent_length: float
    parent_width: float
    module: int

    @property
    def area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    @property
    def perimeter_mm(self) -> float:
        return 2.0 * (self.length + self.width)

    @property
    def max_side_mm(self) -> float:
        return max(self.length, self.width)

    @property
    def parent_max_side_mm(self) -> float:
        return max(self.parent_length, self.parent_width)

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "material_id": self.material_id,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "parent_length_mm": _round(self.parent_length),
            "parent_width_mm": _round(self.parent_width),
            "area_m2": _round(self.area_m2, 6),
            "module": self.module,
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
class Usage:
    """一条 BOM 用量：材料、按该材料计量单位的数量与计算依据。"""

    material: Material
    quantity: float
    detail: str

    @property
    def weight_kg(self) -> float:
        return self.material.weight_for(self.quantity)

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.material.id,
            "name": self.material.name,
            "kind": self.material.kind,
            "unit": self.material.unit,
            "quantity": _round(self.quantity, 4),
            "detail": self.detail,
            "weight_kg": _round(self.weight_kg, 4),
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
    frame_series: str
    levels: int
    connection: str
    reuse_cycles: int
    ballast_kg: float
    overhang_mm: float
    module_max_mm: float
    graphic_ratio: float
    led_pitch_mm: float
    faces: int
    vent_slots: int
    load_kg_m2: float
    beam_spacing_mm: float
    beam_span_mm: float
    frame_length_m: float
    corner_count: int
    connector_count: int
    parts: tuple[Part, ...]
    holes: tuple[Hole, ...]
    usages: tuple[Usage, ...]
    materials: Mapping[str, Material]

    # ---------- 几何与用料 ----------
    @property
    def material_list(self) -> tuple[Material, ...]:
        return tuple(self.materials[key] for key in sorted(self.materials))

    def usage(self, kind: str) -> Usage | None:
        return next((usage for usage in self.usages if usage.material.kind == kind), None)

    def usage_quantity(self, kind: str) -> float:
        usage = self.usage(kind)
        return usage.quantity if usage is not None else 0.0

    @property
    def wood_area_m2(self) -> float:
        return self.usage_quantity("wood_board")

    @property
    def acrylic_area_m2(self) -> float:
        return self.usage_quantity("acrylic")

    @property
    def aluminum_length_m(self) -> float:
        return self.usage_quantity("aluminum")

    @property
    def print_area_m2(self) -> float:
        return self.usage_quantity("fabric")

    @property
    def led_count(self) -> int:
        return int(round(self.usage_quantity("led")))

    @property
    def flat_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts)

    @property
    def face_area_m2(self) -> float:
        return self.width * self.height * self.faces / 1_000_000.0

    @property
    def surface_m2(self) -> float:
        return 2.0 * self.face_area_m2

    @property
    def print_ratio(self) -> float:
        total = self.wood_area_m2 + self.acrylic_area_m2 + self.print_area_m2
        return self.print_area_m2 / total if total > 0 else 0.0

    # ---------- 重量 ----------
    @property
    def self_weight_kg(self) -> float:
        return sum(usage.weight_kg for usage in self.usages)

    @property
    def total_weight_kg(self) -> float:
        return self.self_weight_kg + self.ballast_kg

    @property
    def ballast_required_kg(self) -> float:
        return self.self_weight_kg * BALLAST_RATIO

    @property
    def panel_areal_kg_m2(self) -> float:
        usage = self.usage("wood_board")
        return usage.material.weight_per_unit if usage is not None else 0.0

    # ---------- 结构与连接 ----------
    @property
    def aspect_ratio(self) -> float:
        return self.height / self.width if self.width > 0 else math.inf

    @property
    def connector_load_kg(self) -> float:
        return self.total_weight_kg / self.connector_count if self.connector_count > 0 else math.inf

    @property
    def module_count(self) -> int:
        return len(self.parts)

    @property
    def module_max_used_mm(self) -> float:
        return max((part.max_side_mm for part in self.parts), default=0.0)

    # ---------- 灯箱 ----------
    @property
    def power_w(self) -> float:
        return self.led_count * LED_WATT

    @property
    def power_density_w_m2(self) -> float:
        return self.power_w / self.face_area_m2 if self.face_area_m2 > 0 else 0.0

    @property
    def heat_w(self) -> float:
        return self.power_w * HEAT_RATIO

    @property
    def temp_rise_k(self) -> float:
        if self.surface_m2 <= 0:
            return 0.0
        return self.power_w / (HEAT_TRANSFER_W_M2K * self.surface_m2)

    @property
    def vent_area_cm2(self) -> float:
        radius_cm = VENT_HOLE_DIAMETER / 20.0
        return self.vent_slots * math.pi * radius_cm**2

    @property
    def vent_required_cm2(self) -> float:
        return self.power_w / VENT_W_PER_CM2

    # ---------- 地台 ----------
    @property
    def beam_load_n_per_mm(self) -> float:
        if self.structure != "platform" or self.beam_spacing_mm <= 0:
            return 0.0
        areal = self.load_kg_m2 + self.panel_areal_kg_m2
        return areal * GRAVITY / 1_000_000.0 * self.beam_spacing_mm

    @property
    def deflection_mm(self) -> float:
        if self.structure != "platform" or self.beam_span_mm <= 0:
            return 0.0
        inertia = PROFILE_INERTIA[self.frame_series]
        return 5.0 * self.beam_load_n_per_mm * self.beam_span_mm**4 / (384.0 * ELASTIC_MODULUS * inertia)

    @property
    def deflection_limit_mm(self) -> float:
        return self.beam_span_mm / 300.0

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
            "frame_series": self.frame_series,
            "levels": self.levels,
            "connection": self.connection,
            "reuse_cycles": self.reuse_cycles,
            "ballast_kg": _round(self.ballast_kg, 2),
            "overhang_mm": _round(self.overhang_mm),
            "module_max_mm": _round(self.module_max_mm),
            "graphic_ratio": _round(self.graphic_ratio, 4),
            "led_pitch_mm": _round(self.led_pitch_mm),
            "faces": self.faces,
            "vent_slots": self.vent_slots,
            "load_kg_m2": _round(self.load_kg_m2),
            "beam_spacing_mm": _round(self.beam_spacing_mm),
            "beam_span_mm": _round(self.beam_span_mm),
            "frame_length_m": _round(self.frame_length_m, 4),
            "corner_count": self.corner_count,
            "connector_count": self.connector_count,
            "connector_load_kg": _round(self.connector_load_kg, 4),
            "self_weight_kg": _round(self.self_weight_kg, 4),
            "total_weight_kg": _round(self.total_weight_kg, 4),
            "ballast_required_kg": _round(self.ballast_required_kg, 4),
            "aspect_ratio": _round(self.aspect_ratio, 4),
            "module_count": self.module_count,
            "module_max_used_mm": _round(self.module_max_used_mm),
            "wood_area_m2": _round(self.wood_area_m2, 6),
            "acrylic_area_m2": _round(self.acrylic_area_m2, 6),
            "aluminum_length_m": _round(self.aluminum_length_m, 4),
            "print_area_m2": _round(self.print_area_m2, 6),
            "print_ratio": _round(self.print_ratio, 4),
            "led_count": self.led_count,
            "power_w": _round(self.power_w, 4),
            "power_density_w_m2": _round(self.power_density_w_m2, 4),
            "heat_w": _round(self.heat_w, 4),
            "temp_rise_k": _round(self.temp_rise_k, 4),
            "vent_area_cm2": _round(self.vent_area_cm2, 4),
            "vent_required_cm2": _round(self.vent_required_cm2, 4),
            "beam_load_n_per_mm": _round(self.beam_load_n_per_mm, 6),
            "deflection_mm": _round(self.deflection_mm, 4),
            "deflection_limit_mm": _round(self.deflection_limit_mm, 4),
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
            "holes": [hole.to_dict() for hole in self.holes],
            "usages": [usage.to_dict() for usage in self.usages],
        }


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔到所属模块四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def required_connectors(frame_length_m: float, corner_count: int) -> int:
    """连接件数量：每 1.2 m 型材一个连接件，再加角件。"""
    return int(math.ceil(frame_length_m / CONNECTOR_SPACING_M - 1e-9)) + corner_count


def split_modules(face_length: float, face_width: float, module_max: float) -> list[tuple[float, float]]:
    """把一整块面板按 ``module_max`` 均分成可运输模块（每块都不超过上限）。"""
    if face_length <= 0 or face_width <= 0:
        raise ValueError("面板尺寸必须为正")
    columns = max(1, int(math.ceil(face_length / module_max - 1e-9)))
    rows = max(1, int(math.ceil(face_width / module_max - 1e-9)))
    length = face_length / columns
    width = face_width / rows
    return [(length, width) for _ in range(columns * rows)]


def led_module_count(width: float, height: float, pitch: float, faces: int) -> int:
    """灯箱 LED 颗数：按面宽/面高与模组间距排布，逐面累加。"""
    if pitch <= 0 or width <= 0 or height <= 0 or faces <= 0:
        return 0
    columns = int(math.ceil(width / pitch - 1e-9))
    rows = int(math.ceil(height / pitch - 1e-9))
    return columns * rows * faces
