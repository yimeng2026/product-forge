"""光伏支架垂直的领域模型：钢材/铝材、型钢截面、构件、荷载与混凝土基础。

一个支架单件在 ``process`` 里只展开一次：立柱、横梁（檩条）、斜撑、回转轴按型钢截面
与长度给出切割长度；连接板、底板、车棚棚顶按孔位与板厚展开成可排版的钢板件；基础按
抗倾覆反算所需混凝土体积。荷载、弯矩、应力、挠度、稳定与镀锌面积都在这里算，规则、
报价、DXF、Word 与校验都读这一份数据。

单位约定：几何 mm，荷载 kPa（kN/m²），线荷载 kN/m，弯矩 kN·m，应力 MPa，重量 kg。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("Q235", "Q355", "6063")
STEEL_KINDS = ("Q235", "Q355")
ALUMINUM_KIND = "6063"
FINISHES = ("hotdip", "mill", "anodized")

# kg/m³
KIND_DENSITY = {"Q235": 7850.0, "Q355": 7850.0, "6063": 2700.0}
# 强度设计值 MPa
KIND_STRENGTH = {"Q235": 215.0, "Q355": 305.0, "6063": 90.0}
# 弹性模量 MPa
KIND_MODULUS = {"Q235": 206000.0, "Q355": 206000.0, "6063": 70000.0}

WIND_BETA = 1.6  # 风振系数
WIND_SHAPE = 1.3  # 体型系数
CONCRETE_DENSITY_KN_M3 = 24.0
BUCKLING_PHI = 0.8  # 轴压稳定系数（简化）
GALVANIZING_UM = {"C3": 65.0, "C4": 85.0}
CONCRETE_GRADES = ("C25", "C30", "C35", "C40")
MIN_FOUNDATION_DEPTH_MM = 800.0
STEEL_WEIGHT_KN_PER_KG = 0.00981

# 品类 → 构件组成、是否配混凝土基础、挠度限值分母。members 决定下料与校核范围。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "roof_mount": {
        "label": "屋顶支架",
        "members": ("post", "beam", "brace", "connector", "base_plate"),
        "foundation": False,
        "deflection": 200,
    },
    "ground_mount": {
        "label": "地面支架",
        "members": ("post", "beam", "brace", "connector", "base_plate"),
        "foundation": True,
        "deflection": 200,
    },
    "carport": {
        "label": "车棚",
        "members": ("post", "beam", "brace", "canopy", "connector", "base_plate"),
        "foundation": True,
        "deflection": 250,
    },
    "tracker": {
        "label": "跟踪支架",
        "members": ("post", "beam", "brace", "tube", "connector", "base_plate"),
        "foundation": True,
        "deflection": 250,
    },
    "post": {
        "label": "立柱",
        "members": ("post", "connector", "base_plate"),
        "foundation": False,
        "deflection": 200,
    },
    "beam": {
        "label": "横梁",
        "members": ("beam", "connector"),
        "foundation": False,
        "deflection": 200,
    },
    "brace": {
        "label": "斜撑",
        "members": ("brace", "connector"),
        "foundation": False,
        "deflection": 200,
    },
    "connector": {
        "label": "连接件",
        "members": ("connector",),
        "foundation": False,
        "deflection": 200,
    },
    "foundation": {
        "label": "基础",
        "members": ("base_plate",),
        "foundation": True,
        "deflection": 200,
    },
    "inverter_bracket": {
        "label": "逆变器支架",
        "members": ("post", "beam", "connector", "base_plate"),
        "foundation": False,
        "deflection": 200,
    },
}


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


class DesignError(ValueError):
    """设计无法分解为可加工的构件与板件。"""


@dataclass(frozen=True)
class Section:
    """型钢截面：C 型钢与方管按薄壁中线近似算截面特性。"""

    key: str
    shape: str
    height: float
    width: float
    lip: float
    thickness: float

    @property
    def is_aluminum(self) -> bool:
        return self.key.startswith("AL")

    @property
    def density_kg_m3(self) -> float:
        return 2700.0 if self.is_aluminum else 7850.0

    @property
    def area_mm2(self) -> float:
        if self.shape == "C":
            return self.thickness * (self.height + 2.0 * self.width + 2.0 * self.lip)
        return self.height * self.width - (self.height - 2.0 * self.thickness) * (self.width - 2.0 * self.thickness)

    @property
    def inertia_mm4(self) -> float:
        if self.shape == "C":
            web = self.thickness * self.height**3 / 12.0
            flanges = 2.0 * self.width * self.thickness * (self.height / 2.0) ** 2
            return web + flanges
        outer = self.width * self.height**3
        inner = (self.width - 2.0 * self.thickness) * (self.height - 2.0 * self.thickness) ** 3
        return (outer - inner) / 12.0

    @property
    def modulus_mm3(self) -> float:
        return self.inertia_mm4 / (self.height / 2.0)

    @property
    def perimeter_mm(self) -> float:
        if self.shape == "C":
            return 2.0 * (self.height + 2.0 * self.width + 2.0 * self.lip)
        return 4.0 * (self.height + self.width) - 8.0 * self.thickness

    @property
    def weight_kg_per_m(self) -> float:
        return self.area_mm2 / 1_000_000.0 * self.density_kg_m3

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "shape": self.shape,
            "height_mm": _round(self.height),
            "width_mm": _round(self.width),
            "lip_mm": _round(self.lip),
            "thickness_mm": _round(self.thickness),
            "area_mm2": _round(self.area_mm2),
            "inertia_mm4": _round(self.inertia_mm4),
            "modulus_mm3": _round(self.modulus_mm3),
        }


SECTIONS: dict[str, Section] = {
    key: section
    for section in (
        Section("C80x40x15x2.5", "C", 80.0, 40.0, 15.0, 2.5),
        Section("C100x50x20x3.0", "C", 100.0, 50.0, 20.0, 3.0),
        Section("C120x60x20x3.0", "C", 120.0, 60.0, 20.0, 3.0),
        Section("C140x60x20x3.5", "C", 140.0, 60.0, 20.0, 3.5),
        Section("C160x60x20x4.0", "C", 160.0, 60.0, 20.0, 4.0),
        Section("SHS60x40x2.5", "SHS", 60.0, 40.0, 0.0, 2.5),
        Section("SHS80x40x3.0", "SHS", 80.0, 40.0, 0.0, 3.0),
        Section("SHS100x50x3.5", "SHS", 100.0, 50.0, 0.0, 3.5),
        Section("SHS120x60x4.0", "SHS", 120.0, 60.0, 0.0, 4.0),
        Section("SHS150x100x5.0", "SHS", 150.0, 100.0, 0.0, 5.0),
        Section("AL60x40x2.0", "SHS", 60.0, 40.0, 0.0, 2.0),
        Section("AL80x40x2.5", "SHS", 80.0, 40.0, 0.0, 2.5),
        Section("AL100x50x2.5", "SHS", 100.0, 50.0, 0.0, 2.5),
    )
    for key in [section.key]
}

STEEL_SECTIONS = tuple(key for key in SECTIONS if not SECTIONS[key].is_aluminum)
ALUMINUM_SECTIONS = tuple(key for key in SECTIONS if SECTIONS[key].is_aluminum)


def section_of(key: str) -> Section:
    if key not in SECTIONS:
        raise DesignError(f"型钢规格未知：{key}")
    return SECTIONS[key]


@dataclass(frozen=True)
class Material:
    """钢板材料：牌号、板厚、标准板与单价。型钢的截面与板厚另由 sections 指定。"""

    id: str
    name: str
    kind: str
    thickness: float
    sheet_length: float
    sheet_width: float
    price_per_kg: float
    density: float
    finish: str

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    @property
    def strength_mpa(self) -> float:
        return KIND_STRENGTH.get(self.kind, 215.0)

    @property
    def modulus_mpa(self) -> float:
        return KIND_MODULUS.get(self.kind, 206000.0)

    @property
    def is_aluminum(self) -> bool:
        return self.kind == ALUMINUM_KIND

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
            price_per_kg=float(raw["price_per_kg"]),
            density=float(raw.get("density_kg_m3", KIND_DENSITY.get(kind, 7850.0))),
            finish=str(raw["finish"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "thickness_mm": _round(self.thickness),
            "finish": self.finish,
            "density_kg_m3": self.density,
        }


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的牌号未知：{material.kind}")
        if material.finish not in FINISHES:
            raise DesignError(f"材料 {material.id} 的表面处理未知：{material.finish}")
        if material.thickness <= 0:
            raise DesignError(f"材料 {material.id} 的板厚必须为正")
        if min(material.sheet_length, material.sheet_width) <= 0:
            raise DesignError(f"材料 {material.id} 的标准板尺寸必须为正")
        if material.price_per_kg <= 0:
            raise DesignError(f"材料 {material.id} 的单价必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class LoadCase:
    """基本风压、高度系数、雪压与地面粗糙度类别。"""

    basic_wind_kpa: float
    height_coefficient: float
    snow_kpa: float
    snow_factor: float
    exposure: str

    @property
    def wind_kpa(self) -> float:
        return WIND_BETA * WIND_SHAPE * self.height_coefficient * self.basic_wind_kpa

    @property
    def snow_load_kpa(self) -> float:
        return self.snow_factor * self.snow_kpa

    @property
    def control_kpa(self) -> float:
        return max(self.wind_kpa, self.snow_load_kpa)

    @property
    def required_zinc_um(self) -> float:
        return GALVANIZING_UM.get(self.exposure, 65.0)


def load_case(design: Mapping[str, Any]) -> LoadCase:
    site = design["site"]
    exposure = str(site["exposure"])
    if exposure not in GALVANIZING_UM:
        raise DesignError(f"地面粗糙度类别未知：{exposure}")
    case = LoadCase(
        basic_wind_kpa=float(site["basic_wind_pressure_kpa"]),
        height_coefficient=float(site["height_coefficient"]),
        snow_kpa=float(site["snow_load_kpa"]),
        snow_factor=float(site["snow_factor"]),
        exposure=exposure,
    )
    if case.basic_wind_kpa <= 0 or case.snow_kpa < 0:
        raise DesignError("基本风压必须为正，雪压不能为负")
    if case.height_coefficient <= 0 or case.snow_factor <= 0:
        raise DesignError("高度系数与积雪分布系数必须为正")
    return case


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
class Part:
    """一个构件：钢板件有长宽与孔位，型钢件有截面与切割长度。"""

    id: str
    key: str
    role: str
    kind: str  # plate / profile
    length: float
    width: float
    thickness: float
    quantity: int
    density: float
    section: str | None = None
    holes: tuple[Hole, ...] = ()
    bend_count: int = 0

    @property
    def is_plate(self) -> bool:
        return self.kind == "plate"

    @property
    def is_steel(self) -> bool:
        return self.density > 5000.0

    @property
    def area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0 if self.is_plate else 0.0

    @property
    def section_area_mm2(self) -> float:
        return section_of(self.section).area_mm2 if self.section else 0.0

    @property
    def perimeter_mm(self) -> float:
        return 2.0 * (self.length + self.width) if self.is_plate else 0.0

    @property
    def weight_kg(self) -> float:
        if self.is_plate:
            return self.area_m2 * (self.thickness / 1000.0) * self.density
        return self.section_area_mm2 * self.length * self.density / 1_000_000_000.0

    @property
    def surface_m2(self) -> float:
        if self.is_plate:
            return 2.0 * self.area_m2
        return section_of(self.section).perimeter_mm * self.length / 1_000_000.0

    @property
    def cut_length_mm(self) -> float:
        if not self.is_plate:
            return self.length
        return self.perimeter_mm + sum(math.pi * hole.diameter for hole in self.holes)

    @property
    def bend_length_mm(self) -> float:
        return self.bend_count * self.length if self.is_plate else 0.0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "kind": self.kind,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "thickness_mm": _round(self.thickness),
            "quantity": self.quantity,
            "area_m2": _round(self.area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "surface_m2": _round(self.surface_m2, 6),
            "bend_count": self.bend_count,
            "holes": [hole.to_dict() for hole in self.holes],
        }
        if self.section is not None:
            data["section"] = self.section
        return data


@dataclass(frozen=True)
class Foundation:
    """混凝土独立基础：体积按抗倾覆反算，埋深与强度等级受规则约束。"""

    length: float
    width: float
    depth: float
    grade: str

    @property
    def volume_m3(self) -> float:
        return self.length * self.width * self.depth / 1_000_000_000.0

    @property
    def footprint_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    @property
    def weight_kn(self) -> float:
        return self.volume_m3 * CONCRETE_DENSITY_KN_M3

    @property
    def lever_m(self) -> float:
        return self.length / 1000.0 / 2.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "depth_mm": _round(self.depth),
            "grade": self.grade,
            "volume_m3": _round(self.volume_m3, 4),
            "weight_kn": _round(self.weight_kn, 3),
        }


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    material: Material
    quantity: int
    span: float
    height: float
    tilt: float
    module_length: float
    module_width: float
    modules_per_row: int
    rows: int
    beam_spacing: float
    row_spacing: float
    foundation_spacing: float
    bolt_diameter: float
    connector_holes: int
    hole_edge: float
    hole_pitch: float
    brace_angle: float
    zinc_um: float
    sections: Mapping[str, str]
    parts: tuple[Part, ...]
    foundation: Foundation | None
    loads: LoadCase

    # ---- 构件分组 ----
    @property
    def plate_parts(self) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.is_plate)

    @property
    def profile_parts(self) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if not part.is_plate)

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    @property
    def members(self) -> tuple[str, ...]:
        return tuple(str(value) for value in CATEGORY_SPEC[self.category]["members"])

    @property
    def section_key(self) -> str:
        for key in ("post", "beam", "brace", "tube"):
            if key in self.sections:
                return str(self.sections[key])
        return next(iter(self.sections.values())) if self.sections else ""

    @property
    def deflection_limit(self) -> int:
        return int(CATEGORY_SPEC[self.category]["deflection"])

    @property
    def post_count(self) -> int:
        part = self.part("post")
        return part.quantity if part else 0

    @property
    def beam_count(self) -> int:
        part = self.part("beam")
        return part.quantity if part else 0

    @property
    def brace_count(self) -> int:
        part = self.part("brace")
        return part.quantity if part else 0

    # ---- 面积、重量、镀锌面 ----
    @property
    def plate_area_m2(self) -> float:
        return sum(part.area_m2 * part.quantity for part in self.plate_parts)

    @property
    def plate_weight_kg(self) -> float:
        return sum(part.weight_kg * part.quantity for part in self.plate_parts)

    @property
    def profile_weight_kg(self) -> float:
        return sum(part.weight_kg * part.quantity for part in self.profile_parts)

    @property
    def steel_weight_kg(self) -> float:
        return sum(part.weight_kg * part.quantity for part in self.parts if part.is_steel)

    @property
    def aluminum_weight_kg(self) -> float:
        return sum(part.weight_kg * part.quantity for part in self.parts if not part.is_steel)

    @property
    def weight_kg(self) -> float:
        return self.plate_weight_kg + self.profile_weight_kg

    @property
    def galvanized_area_m2(self) -> float:
        if self.material.finish != "hotdip":
            return 0.0
        return sum(part.surface_m2 * part.quantity for part in self.parts if part.is_steel)

    @property
    def cut_length_mm(self) -> float:
        return sum(part.cut_length_mm * part.quantity for part in self.parts)

    @property
    def bend_length_mm(self) -> float:
        return sum(part.bend_length_mm * part.quantity for part in self.parts)

    @property
    def weld_length_mm(self) -> float:
        length = 0.0
        for part in self.parts:
            if part.key == "post" and part.section:
                length += part.quantity * section_of(part.section).perimeter_mm
            elif part.key == "brace" and part.section:
                length += part.quantity * 2.0 * section_of(part.section).perimeter_mm
            elif part.key == "tube" and part.section:
                length += part.quantity * section_of(part.section).perimeter_mm
        return length

    @property
    def bolt_count(self) -> int:
        return sum(len(part.holes) * part.quantity for part in self.plate_parts)

    @property
    def concrete_volume_m3(self) -> float:
        return self.foundation.volume_m3 if self.foundation else 0.0

    # ---- 力学计算 ----
    @property
    def beam_line_load(self) -> float:
        """横梁线荷载 q = 控制荷载 × 受荷宽度（kN/m）。"""
        return self.loads.control_kpa * self.beam_spacing / 1000.0

    @property
    def beam_moment(self) -> float:
        """简支横梁跨中弯矩 M = qL²/8（kN·m）。"""
        return self.beam_line_load * (self.span / 1000.0) ** 2 / 8.0

    @property
    def beam_section(self) -> Section | None:
        key = self.sections.get("beam")
        return section_of(str(key)) if key else None

    @property
    def post_section(self) -> Section | None:
        key = self.sections.get("post")
        return section_of(str(key)) if key else None

    @property
    def beam_stress(self) -> float:
        """弯曲应力 σ = M/W（MPa）；无横梁时返回 0。"""
        section = self.beam_section
        if section is None:
            return 0.0
        return self.beam_moment * 1_000_000.0 / section.modulus_mm3

    @property
    def beam_deflection(self) -> float:
        """挠度 δ = 5qL⁴/(384EI)（mm）；q 以 N/mm 代入。"""
        section = self.beam_section
        if section is None:
            return 0.0
        q = self.beam_line_load  # kN/m 与 N/mm 数值相同
        return (
            5.0
            * q
            * self.span**4
            / (384.0 * self.material.modulus_mpa * section.inertia_mm4)
        )

    @property
    def post_axial(self) -> float:
        """立柱轴压 N = 各横梁端反力之和 + 构件自重（kN）。"""
        reactions = self.beam_count * self.beam_line_load * (self.span / 1000.0) / 2.0
        self_weight = (self.profile_weight_kg + self.plate_weight_kg) * STEEL_WEIGHT_KN_PER_KG
        return reactions + self_weight

    @property
    def post_stress(self) -> float:
        """轴压稳定应力 N/(φA)（MPa）；无立柱时返回 0。"""
        section = self.post_section
        if section is None:
            return 0.0
        return self.post_axial * 1000.0 / (BUCKLING_PHI * section.area_mm2)

    @property
    def overturning_moment(self) -> float:
        """单个基础的倾覆力矩：风压 × 受荷面积 × 受风高度（kN·m）。"""
        tributary = (self.span / 1000.0) * (self.beam_spacing / 1000.0)
        return self.loads.wind_kpa * tributary * (self.height / 1000.0)

    @property
    def required_foundation_volume(self) -> float:
        """抗倾覆反算的最小混凝土体积：配重 ≥ 倾覆力矩 / 力臂，且不小于埋深体积。"""
        if self.foundation is None:
            return 0.0
        lever = max(self.foundation.lever_m, 0.1)
        counterweight = self.overturning_moment / lever
        volume = counterweight / CONCRETE_DENSITY_KN_M3
        minimum = self.foundation.footprint_m2 * (MIN_FOUNDATION_DEPTH_MM / 1000.0)
        return max(volume, minimum)

    @property
    def drainage_spacing(self) -> float:
        return self.module_length * 1.2

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.material.thickness),
            "finish": self.material.finish,
            "quantity": self.quantity,
            "span_mm": _round(self.span),
            "height_mm": _round(self.height),
            "tilt_deg": _round(self.tilt),
            "module_length_mm": _round(self.module_length),
            "module_width_mm": _round(self.module_width),
            "modules_per_row": self.modules_per_row,
            "rows": self.rows,
            "beam_spacing_mm": _round(self.beam_spacing),
            "row_spacing_mm": _round(self.row_spacing),
            "foundation_spacing_mm": _round(self.foundation_spacing),
            "bolt_diameter_mm": _round(self.bolt_diameter),
            "connector_holes": self.connector_holes,
            "hole_edge_mm": _round(self.hole_edge),
            "hole_pitch_mm": _round(self.hole_pitch),
            "brace_angle_deg": _round(self.brace_angle),
            "zinc_um": _round(self.zinc_um),
            "sections": {key: str(value) for key, value in self.sections.items()},
            "plate_area_m2": _round(self.plate_area_m2, 6),
            "plate_weight_kg": _round(self.plate_weight_kg, 4),
            "profile_weight_kg": _round(self.profile_weight_kg, 4),
            "steel_weight_kg": _round(self.steel_weight_kg, 4),
            "aluminum_weight_kg": _round(self.aluminum_weight_kg, 4),
            "weight_kg": _round(self.weight_kg, 4),
            "galvanized_area_m2": _round(self.galvanized_area_m2, 6),
            "cut_length_mm": _round(self.cut_length_mm),
            "bend_length_mm": _round(self.bend_length_mm),
            "weld_length_mm": _round(self.weld_length_mm),
            "bolt_count": self.bolt_count,
            "concrete_volume_m3": _round(self.concrete_volume_m3, 4),
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
        }
        if self.foundation is not None:
            data["foundation"] = self.foundation.to_dict()
        return data


def hole_edge_distance(hole: Hole, part: Part) -> float:
    """孔边到板件四边的最近净距（mm）。"""
    return min(
        hole.x - hole.radius,
        part.length - (hole.x + hole.radius),
        hole.y - hole.radius,
        part.width - (hole.y + hole.radius),
    )


def hole_center_margin(hole: Hole, part: Part) -> float:
    """孔心到板件四边的最近距离（mm），即节点连接的孔边距。"""
    return min(hole.x, part.length - hole.x, hole.y, part.width - hole.y)


def min_hole_pitch(part: Part) -> float:
    """板件上任意两孔的最小中心距（mm）；不足两孔时返回无穷大。"""
    best = math.inf
    holes = part.holes
    for index, first in enumerate(holes):
        for second in holes[index + 1 :]:
            best = min(best, math.hypot(first.x - second.x, first.y - second.y))
    return best
