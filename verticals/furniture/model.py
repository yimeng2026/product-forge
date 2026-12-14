"""家具垂直的数据模型。尺寸单位 mm，金额用 Decimal。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping

MILLION = Decimal(1_000_000)
THOUSAND = Decimal(1000)

PANEL_ROLES = (
    "side",
    "top",
    "bottom",
    "back",
    "shelf",
    "door",
    "drawer_front",
    "drawer_side",
    "drawer_inner",
    "drawer_bottom",
    "plinth",
)
HOLE_PURPOSES = ("hinge_cup", "hinge_plate", "shelf_pin", "slide", "handle")
EDGE_KEYS = ("L1", "L2", "W1", "W2")


def mm(value: float) -> float:
    """尺寸统一保留 3 位小数，避免浮点尾数进入下料数据。"""
    return round(float(value), 3)


def _money(value: Any) -> Decimal:
    return Decimal(str(value))


def load_materials(design: Mapping[str, Any]) -> dict[str, Material]:
    return {item["id"]: Material.from_dict(item) for item in design["materials"]}


def load_hardware(design: Mapping[str, Any]) -> dict[str, Hardware]:
    return {item["id"]: Hardware.from_dict(item) for item in design["hardware"]}


def load_bands(design: Mapping[str, Any]) -> dict[str, EdgeBand]:
    return {item["id"]: EdgeBand.from_dict(item) for item in design["edge_banding"]["bands"]}


@dataclass(frozen=True)
class Material:
    """板材（标准大板）。纹理方向沿大板长度方向。"""

    id: str
    name: str
    thickness: float
    sheet_length: float
    sheet_width: float
    grain: bool
    price_per_sheet: Decimal
    density: float | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Material":
        return cls(
            id=data["id"],
            name=data["name"],
            thickness=float(data["thickness"]),
            sheet_length=float(data["sheet"]["length"]),
            sheet_width=float(data["sheet"]["width"]),
            grain=bool(data["grain"]),
            price_per_sheet=_money(data["price_per_sheet"]),
            density=float(data["density_kg_m3"]) if data.get("density_kg_m3") is not None else None,
        )


@dataclass(frozen=True)
class Hardware:
    id: str
    role: str
    name: str
    unit: str
    unit_price: Decimal
    slide_length: float | None
    hole_spacing: float | None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Hardware":
        return cls(
            id=data["id"],
            role=data["role"],
            name=data["name"],
            unit=data["unit"],
            unit_price=_money(data["unit_price"]),
            slide_length=float(data["slide_length"]) if data.get("slide_length") is not None else None,
            hole_spacing=float(data["hole_spacing"]) if data.get("hole_spacing") is not None else None,
        )


@dataclass(frozen=True)
class EdgeBand:
    id: str
    name: str
    thickness: float
    price_per_m: Decimal

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EdgeBand":
        return cls(
            id=data["id"],
            name=data["name"],
            thickness=float(data["thickness"]),
            price_per_m=_money(data["price_per_m"]),
        )


@dataclass(frozen=True)
class Hole:
    """板件上的孔。u 沿板件长度方向，v 沿宽度方向，均从板件边缘量起。"""

    id: str
    purpose: str
    face: str  # front：朝外可见面；back：朝内面
    u: float
    v: float
    diameter: float
    depth: float
    through: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "purpose": self.purpose,
            "face": self.face,
            "u_mm": self.u,
            "v_mm": self.v,
            "diameter_mm": self.diameter,
            "depth_mm": self.depth,
            "through": self.through,
        }


@dataclass(frozen=True)
class Panel:
    """一块下料板件。length 沿件的长度方向（有纹理时即纹理方向）。"""

    id: str
    cabinet_id: str
    role: str
    name: str
    material_id: str
    thickness: float
    length: float
    width: float
    qty: int
    grain_aligned: bool
    bands: Mapping[str, str]  # 边 → 封边 id；L1/L2 沿长度方向，W1/W2 沿宽度方向
    holes: tuple[Hole, ...]
    # 孔位坐标 (u, v) 是从板件哪一面看的：front 正面（朝外可见面）/ back 背面（朝内面）。
    # DXF 导出据此把孔位翻成正面朝上的视图。
    hole_view: str = "front"

    @property
    def piece_area_m2(self) -> Decimal:
        return Decimal(str(self.length)) * Decimal(str(self.width)) / MILLION

    @property
    def total_area_m2(self) -> Decimal:
        return self.piece_area_m2 * self.qty

    @property
    def band_length_m(self) -> Decimal:
        """该板件（含数量）的封边净长。"""
        return sum(self.band_length_by_id().values(), Decimal(0))

    def band_length_by_id(self) -> dict[str, Decimal]:
        """按封边 id 分别统计该板件（含数量）的封边净长。"""
        lengths: dict[str, Decimal] = {}
        for edge, band_id in self.bands.items():
            edge_length = Decimal(str(self.length if edge in ("L1", "L2") else self.width))
            lengths[band_id] = lengths.get(band_id, Decimal(0)) + edge_length * self.qty / THOUSAND
        return lengths

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "cabinet_id": self.cabinet_id,
            "role": self.role,
            "name": self.name,
            "material_id": self.material_id,
            "thickness_mm": self.thickness,
            "length_mm": self.length,
            "width_mm": self.width,
            "qty": self.qty,
            "grain_aligned": self.grain_aligned,
            "bands": dict(self.bands),
            "holes": [hole.to_dict() for hole in self.holes],
            "area_m2": round(float(self.piece_area_m2), 6),
        }
