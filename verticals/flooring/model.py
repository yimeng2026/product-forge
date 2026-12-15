"""地板/木饰面垂直的领域模型：材料、板条部件、企口/锁扣、含水率与耐磨层。

一个单件在 ``process`` 里只展开一次：先按铺装面积与单片面积反算片数与含损耗的订货
片数，再按品类生成板条部件（护墙板多一条背衬加强条），企口/锁扣尺寸由设计给出并受
板厚比例约束。排版、报价、DXF、Word 与校验都读这一份部件数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("oak", "walnut", "plywood", "spc", "mdf")
SURFACES = ("uv", "melamine", "wear_layer")
JOINTS = ("tongue", "click", "none")
PATTERNS = ("straight", "herringbone", "chevron")
WEAR_CLASSES = ("AC3", "AC4", "AC5")

# kg/m³
DENSITY = {
    "oak": 700.0,
    "walnut": 660.0,
    "plywood": 620.0,
    "spc": 2000.0,
    "mdf": 750.0,
}

# 耐磨等级 → 耐磨层厚度（mm）。SPC 的耐磨层压在石塑基材上，只有 0.3 / 0.5 两档。
WEAR_LAYER = {
    "default": {"AC3": 0.3, "AC4": 0.45, "AC5": 0.6},
    "spc": {"AC3": 0.3, "AC4": 0.5},
}

# 含水率区间（%）：实木 6–12、多层 6–10、强化/SPC 4–8。
MOISTURE_BAND = {
    "oak": (6.0, 12.0),
    "walnut": (6.0, 12.0),
    "plywood": (6.0, 10.0),
    "mdf": (4.0, 8.0),
    "spc": (4.0, 8.0),
}

# 品类 → 拼花、接缝、板厚窗口、可用材料与表面、损耗率。joint 决定开槽边，pattern 决定
# 排版损耗与拼花规则，thicknesses 是品类限窗。
CATEGORY_SPEC: dict[str, dict[str, Any]] = {
    "solid_wood_floor": {
        "label": "实木地板",
        "pattern": "straight",
        "joint": "tongue",
        "thicknesses": (15.0, 18.0),
        "kinds": (("oak", "uv"), ("walnut", "uv")),
        "waste": 0.05,
    },
    "engineered_floor": {
        "label": "多层实木地板",
        "pattern": "straight",
        "joint": "tongue",
        "thicknesses": (12.0, 15.0, 18.0),
        "kinds": (("plywood", "uv"), ("plywood", "melamine")),
        "waste": 0.05,
    },
    "laminate_floor": {
        "label": "强化地板",
        "pattern": "straight",
        "joint": "click",
        "thicknesses": (8.0, 12.0),
        "kinds": (("mdf", "wear_layer"),),
        "waste": 0.05,
    },
    "spc_floor": {
        "label": "SPC 石塑地板",
        "pattern": "straight",
        "joint": "click",
        "thicknesses": (8.0, 12.0),
        "kinds": (("spc", "wear_layer"),),
        "waste": 0.05,
    },
    "herringbone": {
        "label": "人字拼",
        "pattern": "herringbone",
        "joint": "tongue",
        "thicknesses": (12.0, 15.0),
        "kinds": (("oak", "uv"), ("walnut", "uv"), ("plywood", "uv")),
        "waste": 0.10,
    },
    "chevron": {
        "label": "鱼骨拼",
        "pattern": "chevron",
        "joint": "tongue",
        "thicknesses": (12.0, 15.0),
        "kinds": (("oak", "uv"), ("walnut", "uv"), ("plywood", "uv")),
        "waste": 0.12,
    },
    "wall_panel": {
        "label": "护墙板",
        "pattern": "straight",
        "joint": "tongue",
        "thicknesses": (12.0, 15.0, 18.0),
        "kinds": (("oak", "uv"), ("mdf", "melamine"), ("plywood", "uv")),
        "waste": 0.05,
    },
    "skirting": {
        "label": "踢脚线",
        "pattern": "straight",
        "joint": "none",
        "thicknesses": (12.0, 15.0),
        "kinds": (("mdf", "melamine"), ("oak", "uv"), ("plywood", "melamine")),
        "waste": 0.05,
    },
    "stair_tread": {
        "label": "楼梯踏步",
        "pattern": "straight",
        "joint": "none",
        "thicknesses": (18.0,),
        "kinds": (("oak", "uv"), ("walnut", "uv")),
        "waste": 0.05,
    },
    "edge_trim": {
        "label": "收边条",
        "pattern": "straight",
        "joint": "none",
        "thicknesses": (8.0, 12.0),
        "kinds": (("mdf", "melamine"), ("oak", "uv")),
        "waste": 0.05,
    },
}

# 部件边：top / bottom 是长边，left / right 是端边。
ALL_SIDES = ("top", "bottom", "left", "right")

# 护墙板背衬加强条的固定宽度（mm）。
STIFFENER_WIDTH_MM = 60.0

# 企口/锁扣与板厚的比例（设计按此给出尺寸，规则再校验是否落在窗口内）。
TONGUE_THICKNESS_RATIO = 0.34
TONGUE_WIDTH_RATIO = 0.30
GROOVE_DEPTH_RATIO = 0.45
CLICK_DEPTH_RATIO = 0.42
CLICK_ANGLE_DEG = 45.0


class DesignError(ValueError):
    """设计无法分解为可加工的板条与部件。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


def _ceil(value: float) -> int:
    """向上取整，先抹掉浮点尾差，避免 12.000000001 变 13。"""
    return int(math.ceil(round(float(value), 9)))


def piece_count(coverage_m2: float, piece_area_m2: float, waste_rate: float) -> tuple[int, int]:
    """（净片数, 含损耗订货片数）：净片数 = ceil(面积 / 单片面积)。"""
    if coverage_m2 <= 0 or piece_area_m2 <= 0:
        raise DesignError("铺装面积与单片面积必须为正")
    net = _ceil(coverage_m2 / piece_area_m2)
    order = _ceil(net * (1.0 + float(waste_rate)))
    return net, order


def wear_layer_for(kind: str, wear_class: str) -> float:
    table = WEAR_LAYER.get(kind, WEAR_LAYER["default"])
    return float(table.get(wear_class, 0.0))


def joint_dimensions(joint: str, thickness: float) -> dict[str, float]:
    """按板厚给出企口/锁扣尺寸；设计写入后由 TONGUE_GROOVE 规则复核比例。"""
    if joint == "tongue":
        tongue_thickness = _round(TONGUE_THICKNESS_RATIO * thickness, 1)
        tongue_width = _round(TONGUE_WIDTH_RATIO * thickness, 1)
        groove_depth = _round(max(tongue_width + 1.0, GROOVE_DEPTH_RATIO * thickness), 1)
        return {
            "tongue_width_mm": tongue_width,
            "tongue_thickness_mm": tongue_thickness,
            "groove_depth_mm": groove_depth,
            "click_depth_mm": 0.0,
            "click_angle_deg": 0.0,
        }
    if joint == "click":
        return {
            "tongue_width_mm": 0.0,
            "tongue_thickness_mm": 0.0,
            "groove_depth_mm": 0.0,
            "click_depth_mm": _round(CLICK_DEPTH_RATIO * thickness, 1),
            "click_angle_deg": CLICK_ANGLE_DEG,
        }
    return {
        "tongue_width_mm": 0.0,
        "tongue_thickness_mm": 0.0,
        "groove_depth_mm": 0.0,
        "click_depth_mm": 0.0,
        "click_angle_deg": 0.0,
    }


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
    surface: str
    wear_class: str
    wear_layer_mm: float
    moisture_pct: float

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
        surface = str(raw["surface"])
        wear_class = str(raw.get("wear_class", "AC3"))
        wear_layer = float(raw.get("wear_layer_mm", 0.0))
        return cls(
            id=str(raw["id"]),
            name=str(raw["name"]),
            kind=kind,
            thickness=float(raw["thickness"]),
            sheet_length=float(sheet["length"]),
            sheet_width=float(sheet["width"]),
            price_per_m2=float(raw["price_per_m2"]),
            density=float(raw.get("density_kg_m3", DENSITY.get(kind, 700.0))),
            surface=surface,
            wear_class=wear_class,
            wear_layer_mm=wear_layer,
            moisture_pct=float(raw.get("moisture_pct", 8.0)),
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
            "surface": self.surface,
            "wear_class": self.wear_class,
            "wear_layer_mm": _round(self.wear_layer_mm),
            "moisture_pct": _round(self.moisture_pct, 2),
        }


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.thickness <= 0:
            raise DesignError(f"材料 {material.id} 的板厚必须为正")
        if material.kind not in KINDS:
            raise DesignError(f"材料 {material.id} 的基材未知：{material.kind}")
        if material.surface not in SURFACES:
            raise DesignError(f"材料 {material.id} 的表面处理未知：{material.surface}")
        if material.wear_class not in WEAR_CLASSES:
            raise DesignError(f"材料 {material.id} 的耐磨等级未知：{material.wear_class}")
        if material.wear_layer_mm < 0:
            raise DesignError(f"材料 {material.id} 的耐磨层厚度不能为负")
        if not 0.0 <= material.moisture_pct <= 30.0:
            raise DesignError(f"材料 {material.id} 的含水率超出合理范围：{material.moisture_pct}")
        if min(material.sheet_length, material.sheet_width) <= 0:
            raise DesignError(f"材料 {material.id} 的板材尺寸必须为正")
        if material.price_per_m2 <= 0:
            raise DesignError(f"材料 {material.id} 的单价必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有材料")
    return materials


@dataclass(frozen=True)
class Part:
    """一种下料部件：``quantity`` 是该单件需要的片数，长度/宽度是单片尺寸。"""

    id: str
    key: str
    role: str
    length: float
    width: float
    quantity: int
    edge_band_sides: tuple[str, ...] = ()
    chamfer_sides: tuple[str, ...] = ()
    groove_sides: tuple[str, ...] = ()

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
    def chamfer_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.chamfer_sides) * self.quantity

    @property
    def groove_length_mm(self) -> float:
        return sum(self.side_length(side) for side in self.groove_sides) * self.quantity

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.id,
            "key": self.key,
            "role": self.role,
            "length_mm": _round(self.length),
            "width_mm": _round(self.width),
            "quantity": self.quantity,
            "area_m2": _round(self.area_m2, 6),
            "edge_band_sides": list(self.edge_band_sides),
            "chamfer_sides": list(self.chamfer_sides),
            "groove_sides": list(self.groove_sides),
        }


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    pattern: str
    joint: str
    material: Material
    quantity: int
    coverage_m2: float
    plank_length: float
    plank_width: float
    waste_rate: float
    pieces: int
    order_pieces: int
    length_tolerance: float
    width_tolerance: float
    thickness_tolerance: float
    warpage: float
    tongue_width: float
    tongue_thickness: float
    groove_depth: float
    click_depth: float
    click_angle: float
    pattern_angle: float
    nosing: float
    anti_slip_grooves: int
    groove_spacing: float
    parts: tuple[Part, ...]

    @property
    def thickness(self) -> float:
        return self.material.thickness

    @property
    def surface(self) -> str:
        return self.material.surface

    @property
    def piece_area_m2(self) -> float:
        return self.plank_length * self.plank_width / 1_000_000.0

    @property
    def tread_depth(self) -> float:
        return self.plank_width if self.category == "stair_tread" else 0.0

    @property
    def pattern_ratio(self) -> float:
        if self.pattern in ("herringbone", "chevron") and self.plank_width > 0:
            return self.plank_length / self.plank_width
        return 0.0

    @property
    def order_area_m2(self) -> float:
        return sum(part.area_m2 for part in self.parts)

    @property
    def total_coverage_m2(self) -> float:
        return self.coverage_m2 * self.quantity

    @property
    def total_order_area_m2(self) -> float:
        return self.order_area_m2 * self.quantity

    @property
    def weight_kg(self) -> float:
        return self.order_area_m2 * (self.thickness / 1000.0) * self.material.density

    @property
    def cut_length_mm(self) -> float:
        return sum(part.perimeter_mm for part in self.parts)

    @property
    def groove_length_mm(self) -> float:
        return sum(part.groove_length_mm for part in self.parts)

    @property
    def edge_band_length_mm(self) -> float:
        return sum(part.edge_band_length_mm for part in self.parts)

    @property
    def chamfer_length_mm(self) -> float:
        return sum(part.chamfer_length_mm for part in self.parts)

    @property
    def uv_area_m2(self) -> float:
        return self.order_area_m2 if self.surface == "uv" else 0.0

    def part(self, key: str) -> Part | None:
        return next((part for part in self.parts if part.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.category,
            "pattern": self.pattern,
            "joint": self.joint,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "thickness_mm": _round(self.thickness),
            "surface": self.surface,
            "wear_class": self.material.wear_class,
            "wear_layer_mm": _round(self.material.wear_layer_mm),
            "moisture_pct": _round(self.material.moisture_pct, 2),
            "quantity": self.quantity,
            "coverage_m2": _round(self.coverage_m2, 4),
            "plank_length_mm": _round(self.plank_length),
            "plank_width_mm": _round(self.plank_width),
            "plank_area_m2": _round(self.piece_area_m2, 6),
            "pieces": self.pieces,
            "order_pieces": self.order_pieces,
            "order_area_m2": _round(self.order_area_m2, 6),
            "waste_rate": _round(self.waste_rate, 4),
            "length_tolerance_mm": _round(self.length_tolerance),
            "width_tolerance_mm": _round(self.width_tolerance),
            "thickness_tolerance_mm": _round(self.thickness_tolerance),
            "warpage_mm": _round(self.warpage),
            "tongue_width_mm": _round(self.tongue_width),
            "tongue_thickness_mm": _round(self.tongue_thickness),
            "groove_depth_mm": _round(self.groove_depth),
            "click_depth_mm": _round(self.click_depth),
            "click_angle_deg": _round(self.click_angle),
            "pattern_ratio": _round(self.pattern_ratio),
            "pattern_angle_deg": _round(self.pattern_angle),
            "tread_depth_mm": _round(self.tread_depth),
            "nosing_mm": _round(self.nosing),
            "anti_slip_grooves": self.anti_slip_grooves,
            "groove_spacing_mm": _round(self.groove_spacing),
            "cut_length_mm": _round(self.cut_length_mm),
            "groove_length_mm": _round(self.groove_length_mm),
            "edge_band_length_mm": _round(self.edge_band_length_mm),
            "uv_area_m2": _round(self.uv_area_m2, 6),
            "chamfer_length_mm": _round(self.chamfer_length_mm),
            "weight_kg": _round(self.weight_kg, 4),
            "part_count": len(self.parts),
            "parts": [part.to_dict() for part in self.parts],
        }
