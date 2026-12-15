"""包装/纸箱垂直的领域模型：纸板、压痕、单件展开。

纸板按“类型 + 楞型 + 克重 + 厚度”描述；单件按品类推导展开尺寸、压痕线与用纸面积。
所有几何量只在这里和 process 里计算一次，排版、报价、DXF 与校验共用。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

KINDS = ("corrugated", "kraft", "white_card", "coated")
FLUTES = ("B", "C", "E")
ECT_KN_PER_M = {"B": 4.5, "C": 5.5, "E": 3.0}  # 边压强度参考值
KIND_LABEL = {"corrugated": "瓦楞纸板", "kraft": "牛皮纸", "white_card": "白卡纸", "coated": "双铜纸"}

# 品类 → 展开方式：rsc 为常规开槽箱，tray 为盘式，flat 为平面件
CATEGORIES: dict[str, dict[str, Any]] = {
    "carton": {"label": "纸箱", "blank": "rsc", "glued": True},
    "color_box": {"label": "彩盒", "blank": "rsc", "glued": True},
    "bag": {"label": "手提袋", "blank": "rsc", "glued": True},
    "display_box": {"label": "展示盒", "blank": "tray", "glued": False},
    "label": {"label": "标签", "blank": "flat", "glued": False},
    "insert": {"label": "内衬", "blank": "flat", "glued": False},
    "tray": {"label": "托盘", "blank": "tray", "glued": False},
    "floor_stand": {"label": "纸展架", "blank": "stand", "glued": False},
    "envelope": {"label": "信封", "blank": "envelope", "glued": True},
    "card_box": {"label": "卡盒", "blank": "rsc", "glued": True},
}


class DesignError(ValueError):
    """设计无法展开为可模切的纸制品。"""


def _round(value: float, digits: int = 3) -> float:
    return round(float(value) + 0.0, digits)


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    kind: str
    flute: str | None
    grammage: float  # g/m²
    thickness: float  # mm
    sheet_length: float
    sheet_width: float
    price_per_sheet: float

    @property
    def sheet_area_m2(self) -> float:
        return self.sheet_length * self.sheet_width / 1_000_000.0

    @property
    def sheet_weight_kg(self) -> float:
        return self.sheet_area_m2 * self.grammage / 1000.0

    @property
    def label(self) -> str:
        flute = f"{self.flute} 楞" if self.flute else "无楞"
        return f"{KIND_LABEL.get(self.kind, self.kind)} {flute} {self.grammage:g} g/m²"

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Material":
        sheet = raw["sheet"]
        kind = str(raw["kind"])
        flute = raw.get("flute")
        if kind == "corrugated" and not flute:
            raise DesignError(f"材料 {raw['id']} 是瓦楞纸板，必须写明楞型")
        if kind != "corrugated" and flute:
            raise DesignError(f"材料 {raw['id']} 不是瓦楞纸板，不能有楞型")
        return cls(
            id=str(raw["id"]),
            name=str(raw.get("name") or raw["id"]),
            kind=kind,
            flute=str(flute) if flute else None,
            grammage=float(raw["grammage"]),
            thickness=float(raw["thickness"]),
            sheet_length=float(sheet["length"]),
            sheet_width=float(sheet["width"]),
            price_per_sheet=float(raw["price_per_sheet"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.id,
            "name": self.name,
            "kind": self.kind,
            "flute": self.flute,
            "grammage": _round(self.grammage, 1),
            "thickness_mm": _round(self.thickness),
            "sheet_length_mm": _round(self.sheet_length, 1),
            "sheet_width_mm": _round(self.sheet_width, 1),
            "sheet_area_m2": _round(self.sheet_area_m2, 4),
            "sheet_weight_kg": _round(self.sheet_weight_kg, 4),
            "price_per_sheet": self.price_per_sheet,
        }


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    materials: dict[str, Material] = {}
    for raw in design["materials"]:
        material = Material.from_dict(raw)
        if material.id in materials:
            raise DesignError(f"材料编号重复：{material.id}")
        if material.thickness <= 0 or material.grammage <= 0:
            raise DesignError(f"材料 {material.id} 的厚度与克重必须为正")
        materials[material.id] = material
    if not materials:
        raise DesignError("设计中没有纸板材料")
    return materials


@dataclass(frozen=True)
class Crease:
    """压痕线：orientation 为 v（竖）或 h（横），offset 为距展开图左下角的距离。"""

    orientation: str
    offset: float
    length: float

    def to_dict(self) -> dict[str, Any]:
        return {"orientation": self.orientation, "offset_mm": _round(self.offset), "length_mm": _round(self.length)}


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    material: Material
    quantity: int
    width: float
    depth: float
    height: float
    blank_width: float
    blank_height: float
    creases: tuple[Crease, ...]
    glue_tab: float
    flap: float
    bleed: float
    crease_width: float
    print_colors: int
    print_area_m2: float
    load_kg: float

    @property
    def label(self) -> str:
        return CATEGORIES[self.category]["label"]

    @property
    def blank_area_m2(self) -> float:
        return self.blank_width * self.blank_height / 1_000_000.0

    @property
    def die_length_mm(self) -> float:
        return 2 * (self.blank_width + self.blank_height)

    @property
    def crease_length_mm(self) -> float:
        return sum(crease.length for crease in self.creases)

    @property
    def glue_length_mm(self) -> float:
        return self.glue_tab if CATEGORIES[self.category]["glued"] else 0.0

    @property
    def weight_kg(self) -> float:
        return self.blank_area_m2 * self.material.grammage / 1000.0

    @property
    def footprint_perimeter_m(self) -> float:
        return 2 * (self.width + self.depth) / 1000.0 if self.depth > 0 else 2 * (self.width + self.height) / 1000.0

    def load_capacity_kg(self, ect: Mapping[str, float] | None = None, safety_factor: float = 0.04) -> float:
        """按边压强度的简化承重估算：ECT × 箱底周长 × 安全系数（换算为 kg）。"""
        if not self.material.flute:
            return 0.0
        strength = float((ect or ECT_KN_PER_M).get(self.material.flute, 0.0))
        return strength * self.footprint_perimeter_m * safety_factor * 1000.0 / 9.80665

    def processes(self) -> tuple[str, ...]:
        present = ["die"]
        if self.creases:
            present.append("crease")
        if self.print_colors > 0 and self.print_area_m2 > 0:
            present.append("print")
        if self.glue_length_mm > 0:
            present.append("glue")
        return tuple(present)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.id,
            "name": self.name,
            "category": self.label,
            "material_id": self.material.id,
            "kind": self.material.kind,
            "flute": self.material.flute,
            "grammage": _round(self.material.grammage, 1),
            "thickness_mm": _round(self.material.thickness),
            "quantity": self.quantity,
            "width_mm": _round(self.width),
            "depth_mm": _round(self.depth),
            "height_mm": _round(self.height),
            "blank_width_mm": _round(self.blank_width),
            "blank_height_mm": _round(self.blank_height),
            "blank_area_m2": _round(self.blank_area_m2, 6),
            "weight_kg": _round(self.weight_kg, 4),
            "die_length_mm": _round(self.die_length_mm),
            "crease_count": len(self.creases),
            "crease_length_mm": _round(self.crease_length_mm),
            "glue_tab_mm": _round(self.glue_tab),
            "flap_mm": _round(self.flap),
            "bleed_mm": _round(self.bleed),
            "crease_width_mm": _round(self.crease_width),
            "print_colors": self.print_colors,
            "print_area_m2": _round(self.print_area_m2, 6),
            "load_kg": _round(self.load_kg, 2),
            "load_capacity_kg": _round(self.load_capacity_kg(), 2),
        }
