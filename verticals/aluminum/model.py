"""铝型材/门窗垂直的领域模型：型材系列、玻璃配置、切割清单、五金与抗风压。

一个单件在 ``process`` 里只展开一次：按洞口尺寸扣掉安装间隙得到外框成品尺寸，再按
系列面宽得到内口，按行列数分成若干格；每格是一块固定玻璃或一樘开启扇。外框与
非推拉扇按 45° 组角，推拉扇与中梃、窗台板收边按 90° 下料。排版、报价、DXF、Word
与校验都读这一份型材/玻璃/板材数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

ALLOYS = ("6063-T5", "6063-T6")
GLASS_TYPES = ("annealed", "tempered", "laminated")
OPENINGS = ("casement", "sliding", "tilt_turn", "awning", "louver", "door", "sunroom", "screen", "fixed")

# kg/m³
GLASS_DENSITY = 2500.0
PANEL_DENSITY = 1250.0

# 结构计算：铝型材与玻璃的弹性模量（MPa）。
E_PROFILE_MPA = 70000.0
E_GLASS_MPA = 72000.0

# 风荷载：wk = βgz · μsl · μz · w0。
IMPORTANCE_FACTOR = 1.5
SHAPE_COEFFICIENT = 0.8

# 高度 → 风压高度变化系数（1.0–1.6），超出 100 m 取 1.6。
MU_Z_TABLE: tuple[tuple[float, float], ...] = (
    (10.0, 1.00),
    (20.0, 1.14),
    (30.0, 1.25),
    (50.0, 1.39),
    (80.0, 1.50),
    (100.0, 1.56),
)
MAX_MU_Z = 1.60

# 允许挠度：L/175。
DEFLECTION_RATIO = 175.0

# 每米重量按“系列 × 壁厚”给出（kg/m），示例 60 系列 1.4 mm ≈ 0.95 kg/m。
PROFILE_WEIGHTS: dict[str, dict[float, float]] = {
    "60": {1.4: 0.95, 1.6: 1.06, 1.8: 1.18},
    "70": {1.4: 1.12, 1.8: 1.38, 2.0: 1.52},
    "80": {1.6: 1.46, 2.0: 1.78, 2.2: 1.94},
    "100": {1.8: 2.06, 2.0: 2.26, 2.4: 2.66},
}

# 系列 → 面宽与截面惯性矩（mm⁴）。惯性矩用于抗风压挠度校核。
SERIES_SPEC: dict[str, dict[str, Any]] = {
    "60": {"face_mm": 60.0, "inertia_mm4": 3.2e5, "wall_thicknesses": (1.4, 1.6, 1.8)},
    "70": {"face_mm": 70.0, "inertia_mm4": 5.6e5, "wall_thicknesses": (1.4, 1.8, 2.0)},
    "80": {"face_mm": 80.0, "inertia_mm4": 8.8e5, "wall_thicknesses": (1.6, 2.0, 2.2)},
    "100": {"face_mm": 100.0, "inertia_mm4": 1.6e6, "wall_thicknesses": (1.8, 2.0, 2.4)},
}

# 品类 → 开启方式、开启扇尺寸上限、水密/气密等级下限。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "casement_window": {
        "label": "平开窗", "opening": "casement", "max_sash": (750.0, 1500.0), "min_water": 3, "min_air": 6,
    },
    "sliding_window": {
        "label": "推拉窗", "opening": "sliding", "max_sash": (1200.0, 1600.0), "min_water": 3, "min_air": 5,
    },
    "tilt_turn": {
        "label": "内开内倒", "opening": "tilt_turn", "max_sash": (900.0, 1500.0), "min_water": 4, "min_air": 7,
    },
    "awning_window": {
        "label": "上悬窗", "opening": "awning", "max_sash": (1500.0, 600.0), "min_water": 3, "min_air": 5,
    },
    "louver_window": {
        "label": "百叶窗", "opening": "louver", "max_sash": (1200.0, 1500.0), "min_water": 2, "min_air": 3,
    },
    "aluminum_door": {
        "label": "铝合金门", "opening": "door", "max_sash": (1200.0, 2400.0), "min_water": 3, "min_air": 5,
    },
    "sunroom": {
        "label": "阳光房", "opening": "sunroom", "max_sash": (1500.0, 2400.0), "min_water": 4, "min_air": 6,
    },
    "screen_window": {
        "label": "纱窗", "opening": "screen", "max_sash": (1000.0, 1500.0), "min_water": 2, "min_air": 2,
    },
    "sill_board": {
        "label": "窗台板", "opening": "fixed", "max_sash": (0.0, 0.0), "min_water": 0, "min_air": 0,
    },
    "curtain_wall": {
        "label": "幕墙窗", "opening": "fixed", "max_sash": (1800.0, 3600.0), "min_water": 4, "min_air": 6,
    },
}

# 五金目录：名称、单位与单价。设计中只声明种类与数量。
HARDWARE_CATALOG: dict[str, dict[str, Any]] = {
    "handle": {"name": "执手", "unit": "把", "price": 65.0},
    "friction_stay": {"name": "滑撑", "unit": "副", "price": 38.0},
    "hinge": {"name": "铰链", "unit": "副", "price": 28.0},
    "roller": {"name": "滑轮", "unit": "个", "price": 12.0},
    "lock": {"name": "锁具", "unit": "套", "price": 85.0},
    "transmission": {"name": "传动器", "unit": "套", "price": 120.0},
    "floor_spring": {"name": "地弹簧", "unit": "套", "price": 260.0},
    "louver_blade": {"name": "百叶片", "unit": "片", "price": 8.0},
    "pull_rod": {"name": "拉杆", "unit": "套", "price": 35.0},
    "mesh": {"name": "纱网", "unit": "套", "price": 45.0},
    "magnet_strip": {"name": "磁条", "unit": "套", "price": 18.0},
    "bracket": {"name": "幕墙挂件", "unit": "套", "price": 45.0},
}


class DesignError(ValueError):
    """设计无法分解为可加工的型材、玻璃与板材。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


def _ceil(value: float) -> int:
    """向上取整，先抹掉浮点尾差，避免 12.000000001 变 13。"""
    return int(math.ceil(round(float(value), 9)))


def mu_z_for_height(height_m: float) -> float:
    """风压高度变化系数：按高度查简单表，1.0–1.6。"""
    for limit, value in MU_Z_TABLE:
        if height_m <= limit + 1e-9:
            return float(value)
    return MAX_MU_Z


def wind_pressure(basic_kn_m2: float, height_m: float) -> float:
    """基本风压与高度 → 设计风压 wk（kN/m²）：wk = 1.5 × 0.8 × μz × w0。"""
    return IMPORTANCE_FACTOR * SHAPE_COEFFICIENT * mu_z_for_height(height_m) * float(basic_kn_m2)


def glass_thickness_window(area_m2: float) -> float:
    """按单块玻璃面积给最小厚度窗口：≤1.5 m² 用 5 mm，≤2.5 m² 用 6 mm，更大用 8 mm。"""
    if area_m2 <= 1.5 + 1e-9:
        return 5.0
    if area_m2 <= 2.5 + 1e-9:
        return 6.0
    return 8.0


def required_glass_thickness(area_m2: float, wk_kn_m2: float) -> float:
    """风载与面积反算最小玻璃厚度：t ≥ 10·√(wk·A/12)，并与 5/6/8 mm 窗口取大。"""
    calculated = 10.0 * math.sqrt(max(float(wk_kn_m2), 0.0) * max(float(area_m2), 0.0) / 12.0)
    return max(glass_thickness_window(area_m2), math.ceil(calculated * 10.0 - 1e-9) / 10.0)


def required_drain_holes(unit_width_mm: float, max_spacing_mm: float = 600.0) -> int:
    """每个排水单元的孔数：不少于 2 个，且间距不超过 600 mm。"""
    if unit_width_mm <= 0:
        return 2
    return max(2, _ceil(unit_width_mm / max_spacing_mm) + 1)


def hardware_requirements(
    category: str,
    *,
    sash_count: int,
    pane_count: int,
    sash_height_mm: float,
) -> dict[str, int]:
    """按开启方式与扇数给出五金最低配置。"""
    key = CATEGORY_SPEC.get(category, {}).get("opening", "fixed")
    if category == "sill_board" or sash_count <= 0 and pane_count <= 0:
        return {}
    if key == "casement":
        return {"handle": sash_count, "friction_stay": 2 * sash_count}
    if key == "sliding":
        return {"roller": 2 * sash_count, "lock": sash_count}
    if key == "tilt_turn":
        return {"handle": sash_count, "transmission": sash_count, "hinge": 2 * sash_count}
    if key == "awning":
        return {"friction_stay": 2 * sash_count}
    if key == "louver":
        blades = max(1, _ceil(sash_height_mm / 100.0)) * max(sash_count, 1)
        return {"louver_blade": blades, "pull_rod": max(sash_count, 1)}
    if key == "door":
        return {"handle": max(sash_count, 1), "lock": max(sash_count, 1), "floor_spring": max(sash_count, 1)}
    if key == "sunroom":
        return {"handle": sash_count, "friction_stay": 2 * sash_count}
    if key == "screen":
        return {"mesh": max(sash_count, 1), "magnet_strip": max(sash_count, 1)}
    if category == "curtain_wall":
        return {"bracket": 4 * max(pane_count, 1)}
    return {}


def mitered_frame_count(category: str, sash_count: int) -> int:
    """需要 45° 组角的框数：外框 1 樘，非推拉开启扇每扇 1 樘。"""
    if category == "sill_board":
        return 0
    opening = CATEGORY_SPEC[category]["opening"]
    return 1 + (0 if opening == "sliding" or sash_count <= 0 else sash_count)


def required_corner_cleats(category: str, sash_count: int) -> int:
    """组角角码：每个 45° 组角一个，一樘框 4 个。"""
    return 4 * mitered_frame_count(category, sash_count)


@dataclass(frozen=True)
class ProfileMaterial:
    id: str
    name: str
    series: str
    alloy: str
    wall_thickness: float
    weight_per_m: float
    inertia: float
    price_per_kg: float

    @property
    def face_width(self) -> float:
        return float(SERIES_SPEC[self.series]["face_mm"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": "profile",
            "series": self.series,
            "alloy": self.alloy,
            "wall_thickness_mm": _round(self.wall_thickness),
            "weight_per_m_kg": _round(self.weight_per_m, 4),
            "inertia_mm4": _round(self.inertia, 1),
            "price_per_kg": self.price_per_kg,
        }


@dataclass(frozen=True)
class GlassMaterial:
    id: str
    name: str
    build: str
    glass_type: str
    pane_thickness: float
    lites: int
    air_gap_mm: float
    sheet_length: float
    sheet_width: float
    density: float
    price_per_m2: float

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def total_thickness(self) -> float:
        return self.pane_thickness * self.lites

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.total_thickness / 1000.0) * self.density

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": "glass",
            "build": self.build,
            "glass_type": self.glass_type,
            "pane_thickness_mm": _round(self.pane_thickness),
            "lites": self.lites,
            "air_gap_mm": _round(self.air_gap_mm),
            "sheet_length_mm": _round(self.sheet_length),
            "sheet_width_mm": _round(self.sheet_width),
            "sheet_area_m2": _round(self.sheet_area_m2, 6),
            "sheet_weight_kg": _round(self.sheet_weight_kg, 4),
            "density_kg_m3": self.density,
            "price_per_m2": self.price_per_m2,
        }


@dataclass(frozen=True)
class PanelMaterial:
    id: str
    name: str
    thickness: float
    sheet_length: float
    sheet_width: float
    density: float
    price_per_m2: float

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * (self.thickness / 1000.0) * self.density

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": "panel",
            "thickness_mm": _round(self.thickness),
            "sheet_length_mm": _round(self.sheet_length),
            "sheet_width_mm": _round(self.sheet_width),
            "sheet_area_m2": _round(self.sheet_area_m2, 6),
            "sheet_weight_kg": _round(self.sheet_weight_kg, 4),
            "density_kg_m3": self.density,
            "price_per_m2": self.price_per_m2,
        }


Material = ProfileMaterial | GlassMaterial | PanelMaterial


def material_from_dict(raw: Mapping[str, Any]) -> Material:
    kind = str(raw["kind"])
    if kind == "profile":
        return ProfileMaterial(
            id=str(raw["id"]),
            name=str(raw["name"]),
            series=str(raw["series"]),
            alloy=str(raw["alloy"]),
            wall_thickness=float(raw["wall_thickness_mm"]),
            weight_per_m=float(raw["weight_per_m_kg"]),
            inertia=float(raw["inertia_mm4"]),
            price_per_kg=float(raw["price_per_kg"]),
        )
    if kind == "glass":
        sheet = raw["sheet"]
        return GlassMaterial(
            id=str(raw["id"]),
            name=str(raw["name"]),
            build=str(raw["build"]),
            glass_type=str(raw["glass_type"]),
            pane_thickness=float(raw["pane_thickness_mm"]),
            lites=int(raw["lites"]),
            air_gap_mm=float(raw.get("air_gap_mm", 0.0)),
            sheet_length=float(sheet["length"]),
            sheet_width=float(sheet["width"]),
            density=float(raw.get("density_kg_m3", GLASS_DENSITY)),
            price_per_m2=float(raw["price_per_m2"]),
        )
    if kind == "panel":
        sheet = raw["sheet"]
        return PanelMaterial(
            id=str(raw["id"]),
            name=str(raw["name"]),
            thickness=float(raw["thickness"]),
            sheet_length=float(sheet["length"]),
            sheet_width=float(sheet["width"]),
            density=float(raw.get("density_kg_m3", PANEL_DENSITY)),
            price_per_m2=float(raw["price_per_m2"]),
        )
    raise DesignError(f"材料 {raw.get('id')} 的种类未知：{kind}")


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = material_from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if isinstance(material, ProfileMaterial):
            if material.series not in SERIES_SPEC:
                raise DesignError(f"型材 {material.id} 的系列未知：{material.series}")
            if material.alloy not in ALLOYS:
                raise DesignError(f"型材 {material.id} 的牌号未知：{material.alloy}")
            if material.weight_per_m <= 0 or material.inertia <= 0 or material.price_per_kg <= 0:
                raise DesignError(f"型材 {material.id} 的每米重量、惯性矩与单价必须为正")
        elif isinstance(material, GlassMaterial):
            if material.glass_type not in GLASS_TYPES:
                raise DesignError(f"玻璃 {material.id} 的类型未知：{material.glass_type}")
            if material.pane_thickness <= 0 or not 1 <= material.lites <= 3:
                raise DesignError(f"玻璃 {material.id} 的厚度或层数不合法")
            if min(material.sheet_length, material.sheet_width) <= 0 or material.price_per_m2 <= 0:
                raise DesignError(f"玻璃 {material.id} 的板材尺寸与单价必须为正")
        else:
            if material.thickness <= 0 or min(material.sheet_length, material.sheet_width) <= 0:
                raise DesignError(f"板材 {material.id} 的板厚与板材尺寸必须为正")
            if material.price_per_m2 <= 0 or material.density <= 0:
                raise DesignError(f"板材 {material.id} 的单价与密度必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class ProfileCut:
    id: str
    purpose: str
    length: float
    angle: int
    quantity: int
    material_id: str
    series: str
    wall_thickness: float
    weight_per_m: float

    @property
    def total_length_m(self) -> float:
        return self.length * self.quantity / 1000.0

    @property
    def weight_kg(self) -> float:
        return self.total_length_m * self.weight_per_m

    def to_dict(self) -> dict[str, Any]:
        return {
            "cut_id": self.id,
            "purpose": self.purpose,
            "length_mm": _round(self.length),
            "angle_deg": self.angle,
            "quantity": self.quantity,
            "material_id": self.material_id,
            "series": self.series,
            "wall_thickness_mm": _round(self.wall_thickness),
            "weight_per_m_kg": _round(self.weight_per_m, 4),
            "total_length_m": _round(self.total_length_m, 4),
            "weight_kg": _round(self.weight_kg, 4),
        }


@dataclass(frozen=True)
class Pane:
    id: str
    role: str
    width: float
    height: float
    quantity: int
    material_id: str
    build: str
    glass_type: str
    pane_thickness: float

    @property
    def area_m2(self) -> float:
        return self.width * self.height / 1_000_000.0

    @property
    def perimeter_mm(self) -> float:
        return 2.0 * (self.width + self.height)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pane_id": self.id,
            "role": self.role,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "area_m2": _round(self.area_m2, 6),
            "quantity": self.quantity,
            "material_id": self.material_id,
            "glass_build": self.build,
            "glass_type": self.glass_type,
            "pane_thickness_mm": _round(self.pane_thickness),
        }


@dataclass(frozen=True)
class Panel:
    id: str
    role: str
    length: float
    width: float
    quantity: int
    material_id: str
    thickness: float

    @property
    def area_m2(self) -> float:
        return self.length * self.width / 1_000_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "panel_id": self.id,
            "role": self.role,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "area_m2": _round(self.area_m2, 6),
            "quantity": self.quantity,
            "material_id": self.material_id,
            "thickness_mm": _round(self.thickness),
        }


@dataclass(frozen=True)
class Hardware:
    id: str
    kind: str
    name: str
    quantity: int
    unit: str
    unit_price: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "hardware_id": self.id,
            "kind": self.kind,
            "name": self.name,
            "quantity": self.quantity,
            "unit": self.unit,
            "unit_price": self.unit_price,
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
    opening: str
    quantity: int
    width: float
    height: float
    profile: ProfileMaterial
    glass: GlassMaterial | None
    panel: PanelMaterial | None
    columns: int
    rows: int
    sash_count: int
    sash_width: float
    sash_height: float
    frame_width: float
    frame_height: float
    inner_width: float
    inner_height: float
    cell_width: float
    cell_height: float
    sill_height: float
    water_grade: int
    air_grade: int
    wind_pressure_kpa: float
    profile_span: float
    tributary_width: float
    profile_deflection: float
    glass_span: float
    glass_deflection: float
    deflection_limit: float
    required_glass_thickness: float
    corner_cleats: int
    required_corner_cleats: int
    mitered_frames: int
    drain_units: int
    drain_unit_width: float
    drain_holes_per_unit: int
    drain_hole_diameter: float
    drain_spacing: float
    mullion_spacing: float
    transom_spacing: float
    structural_glue_width: float
    profile_cuts: tuple[ProfileCut, ...]
    panes: tuple[Pane, ...]
    panels: tuple[Panel, ...]
    hardware: tuple[Hardware, ...]
    holes: tuple[Hole, ...]

    @property
    def profile_length_m(self) -> float:
        return sum(cut.total_length_m for cut in self.profile_cuts)

    @property
    def profile_weight_kg(self) -> float:
        return sum(cut.weight_kg for cut in self.profile_cuts)

    @property
    def glass_area_m2(self) -> float:
        return sum(pane.area_m2 * pane.quantity for pane in self.panes)

    @property
    def panel_area_m2(self) -> float:
        return sum(panel.area_m2 * panel.quantity for panel in self.panels)

    @property
    def glass_weight_kg(self) -> float:
        if self.glass is None:
            return 0.0
        return self.glass_area_m2 * (self.glass.total_thickness / 1000.0) * self.glass.density

    @property
    def panel_weight_kg(self) -> float:
        if self.panel is None:
            return 0.0
        return self.panel_area_m2 * (self.panel.thickness / 1000.0) * self.panel.density

    @property
    def weight_kg(self) -> float:
        return self.profile_weight_kg + self.glass_weight_kg + self.panel_weight_kg

    @property
    def hardware_count(self) -> int:
        return sum(row.quantity for row in self.hardware)

    @property
    def pane_count(self) -> int:
        return len(self.panes)

    @property
    def panel_count(self) -> int:
        return len(self.panels)

    @property
    def cut_count(self) -> int:
        return sum(cut.quantity for cut in self.profile_cuts)

    @property
    def drain_hole_count(self) -> int:
        return sum(1 for hole in self.holes if hole.kind == "drain")

    @property
    def max_pane_area_m2(self) -> float:
        return max((pane.area_m2 for pane in self.panes), default=0.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "opening": self.opening,
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "height_mm": _round(self.height),
            "profile_material_id": self.profile.id,
            "profile_series": self.profile.series,
            "alloy": self.profile.alloy,
            "wall_thickness_mm": _round(self.profile.wall_thickness),
            "profile_weight_per_m_kg": _round(self.profile.weight_per_m, 4),
            "glass_material_id": self.glass.id if self.glass else "",
            "glass_build": self.glass.build if self.glass else "",
            "glass_type": self.glass.glass_type if self.glass else "",
            "pane_thickness_mm": _round(self.glass.pane_thickness) if self.glass else 0.0,
            "panel_material_id": self.panel.id if self.panel else "",
            "panel_thickness_mm": _round(self.panel.thickness) if self.panel else 0.0,
            "columns": self.columns,
            "rows": self.rows,
            "sash_count": self.sash_count,
            "sash_width_mm": _round(self.sash_width),
            "sash_height_mm": _round(self.sash_height),
            "frame_width_mm": _round(self.frame_width),
            "frame_height_mm": _round(self.frame_height),
            "inner_width_mm": _round(self.inner_width),
            "inner_height_mm": _round(self.inner_height),
            "cell_width_mm": _round(self.cell_width),
            "cell_height_mm": _round(self.cell_height),
            "sill_height_mm": _round(self.sill_height),
            "water_tightness_grade": self.water_grade,
            "air_tightness_grade": self.air_grade,
            "wind_pressure_kpa": _round(self.wind_pressure_kpa, 4),
            "profile_span_mm": _round(self.profile_span),
            "tributary_width_mm": _round(self.tributary_width),
            "profile_deflection_mm": _round(self.profile_deflection, 4),
            "glass_span_mm": _round(self.glass_span),
            "glass_deflection_mm": _round(self.glass_deflection, 4),
            "deflection_limit_mm": _round(self.deflection_limit, 4),
            "required_glass_thickness_mm": _round(self.required_glass_thickness, 2),
            "corner_cleats": self.corner_cleats,
            "required_corner_cleats": self.required_corner_cleats,
            "mitered_frames": self.mitered_frames,
            "drainage_units": self.drain_units,
            "drainage_unit_width_mm": _round(self.drain_unit_width),
            "drain_holes_per_unit": self.drain_holes_per_unit,
            "drain_hole_diameter_mm": _round(self.drain_hole_diameter),
            "drain_spacing_mm": _round(self.drain_spacing),
            "mullion_spacing_mm": _round(self.mullion_spacing),
            "transom_spacing_mm": _round(self.transom_spacing),
            "structural_glue_width_mm": _round(self.structural_glue_width),
            "profile_length_m": _round(self.profile_length_m, 4),
            "profile_weight_kg": _round(self.profile_weight_kg, 4),
            "glass_area_m2": _round(self.glass_area_m2, 6),
            "panel_area_m2": _round(self.panel_area_m2, 6),
            "glass_weight_kg": _round(self.glass_weight_kg, 4),
            "panel_weight_kg": _round(self.panel_weight_kg, 4),
            "weight_kg": _round(self.weight_kg, 4),
            "hardware_count": self.hardware_count,
            "pane_count": self.pane_count,
            "panel_count": self.panel_count,
            "cut_count": self.cut_count,
            "drain_hole_count": self.drain_hole_count,
            "profile_cuts": [cut.to_dict() for cut in self.profile_cuts],
            "panes": [pane.to_dict() for pane in self.panes],
            "panels": [panel.to_dict() for panel in self.panels],
            "hardware": [row.to_dict() for row in self.hardware],
            "holes": [hole.to_dict() for hole in self.holes],
        }


def hole_edge_distance(hole: Hole, width: float, height: float) -> float:
    """孔到所属矩形件四条边的最近净距。"""
    return min(
        hole.x - hole.radius,
        width - (hole.x + hole.radius),
        hole.y - hole.radius,
        height - (hole.y + hole.radius),
    )


def glass_deflection(pane: Pane, wk_kn_m2: float) -> tuple[float, float]:
    """单块玻璃按 1 m 宽板条计算的挠度与跨度（mm）。"""
    span = min(pane.width, pane.height)
    if span <= 0 or pane.pane_thickness <= 0:
        return 0.0, 0.0
    inertia = 1000.0 * pane.pane_thickness**3 / 12.0
    value = 5.0 * (wk_kn_m2 / 1000.0) * span**4 / (384.0 * E_GLASS_MPA * inertia)
    return value, span


def profile_deflection(item: "Item", wk_kn_m2: float) -> tuple[float, float, float]:
    """外框竖料/横料的最不利挠度、跨度与荷载宽度（mm）。"""
    if item.cell_width <= 0 or item.cell_height <= 0:
        return 0.0, 0.0, 0.0
    inertia = item.profile.inertia
    vertical_span = item.frame_height
    vertical_width = max(item.frame_width / 2.0, item.cell_width)
    horizontal_span = item.frame_width
    horizontal_width = max(item.frame_height / 2.0, item.cell_height)
    vertical = 5.0 * (wk_kn_m2 / 1000.0) * vertical_width * vertical_span**4 / (384.0 * E_PROFILE_MPA * inertia)
    horizontal = 5.0 * (wk_kn_m2 / 1000.0) * horizontal_width * horizontal_span**4 / (384.0 * E_PROFILE_MPA * inertia)
    if vertical >= horizontal:
        return vertical, vertical_span, vertical_width
    return horizontal, horizontal_span, horizontal_width
