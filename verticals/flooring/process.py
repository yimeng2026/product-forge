"""地板/木饰面工艺引擎：设计 → 板条部件、片数、开槽与封边长度。

片数按铺装面积与单片面积反算，再乘（1 + 损耗率）向上取整得到订货片数；部件按品类
生成：地板/拼花/踢脚线/踏步/收边条都是一根板条，护墙板多一条背衬加强条。企口/锁扣
尺寸由设计给出，工艺只校验非负，比例是否合理交给规则包。
"""

from __future__ import annotations

from typing import Any, Mapping

from .model import (
    ALL_SIDES,
    CATEGORY_SPEC,
    STIFFENER_WIDTH_MM,
    DesignError,
    Item,
    Material,
    Part,
    load_materials,
    piece_count,
)

# 品类 → （封边边、倒角边）。长边是 top/bottom，端边是 left/right。
EDGE_BAND_SIDES: dict[str, tuple[str, ...]] = {
    "wall_panel": ALL_SIDES,
    "skirting": ALL_SIDES,
    "stair_tread": ("top", "left", "right"),
    "edge_trim": ("top", "bottom"),
}

CHAMFER_SIDES: dict[str, tuple[str, ...]] = {
    "solid_wood_floor": ALL_SIDES,
    "engineered_floor": ALL_SIDES,
    "laminate_floor": ALL_SIDES,
    "spc_floor": ALL_SIDES,
    "herringbone": ALL_SIDES,
    "chevron": ALL_SIDES,
    "wall_panel": ALL_SIDES,
    "skirting": ("top",),
    "stair_tread": ("top", "left", "right"),
    "edge_trim": ("top", "bottom"),
}


class FlooringProcessEngine:
    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Item]:
        materials = load_materials(design)
        items: list[Item] = []
        seen: set[str] = set()
        for raw in design["items"]:
            item = self._item(raw, materials)
            if item.id in seen:
                raise DesignError(f"单件编号重复：{item.id}")
            seen.add(item.id)
            items.append(item)
        if not items:
            raise DesignError("设计中没有单件")
        return items

    def _item(self, raw: Mapping[str, Any], materials: dict[str, Material]) -> Item:
        item_id = str(raw["id"])
        category = str(raw["category"])
        if category not in CATEGORY_SPEC:
            raise DesignError(f"单件 {item_id} 的品类未知：{category}")
        spec = CATEGORY_SPEC[category]
        pattern = str(spec["pattern"])
        joint = str(spec["joint"])

        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {item_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]

        quantity = int(raw["quantity"])
        if not 1 <= quantity <= 50:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 50 之间")

        coverage = float(raw["coverage_m2"])
        plank_length = float(raw["plank_length_mm"])
        plank_width = float(raw["plank_width_mm"])
        if coverage <= 0:
            raise DesignError(f"单件 {item_id} 的铺装面积必须为正")
        if min(plank_length, plank_width) <= 0:
            raise DesignError(f"单件 {item_id} 的单片长宽必须为正")

        waste_rate = float(raw["waste_rate"])
        if not 0.0 <= waste_rate <= 0.5:
            raise DesignError(f"单件 {item_id} 的损耗率必须在 0 到 0.5 之间")

        tolerances = {
            "length_tolerance_mm": float(raw["length_tolerance_mm"]),
            "width_tolerance_mm": float(raw["width_tolerance_mm"]),
            "thickness_tolerance_mm": float(raw["thickness_tolerance_mm"]),
            "warpage_mm": float(raw["warpage_mm"]),
        }
        for key, value in tolerances.items():
            if value <= 0:
                raise DesignError(f"单件 {item_id} 的 {key} 必须为正")

        joint_fields = {
            "tongue_width_mm": float(raw["tongue_width_mm"]),
            "tongue_thickness_mm": float(raw["tongue_thickness_mm"]),
            "groove_depth_mm": float(raw["groove_depth_mm"]),
            "click_depth_mm": float(raw["click_depth_mm"]),
            "click_angle_deg": float(raw["click_angle_deg"]),
        }
        for key, value in joint_fields.items():
            if value < 0:
                raise DesignError(f"单件 {item_id} 的 {key} 不能为负")

        nosing = float(raw.get("nosing_mm", 0.0))
        grooves = int(raw.get("anti_slip_grooves", 0))
        spacing = float(raw.get("groove_spacing_mm", 0.0))
        pattern_angle = float(raw.get("pattern_angle_deg", 0.0))
        if min(nosing, spacing, pattern_angle) < 0:
            raise DesignError(f"单件 {item_id} 的鼻线、防滑槽间距与拼花角度不能为负")
        if grooves < 0:
            raise DesignError(f"单件 {item_id} 的防滑槽数量不能为负")
        if pattern_angle > 90:
            raise DesignError(f"单件 {item_id} 的拼花切角不能超过 90°")

        pieces, order_pieces = piece_count(coverage, plank_length * plank_width / 1_000_000.0, waste_rate)

        parts = self._parts(item_id, category, joint, plank_length, plank_width, order_pieces)

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            pattern=pattern,
            joint=joint,
            material=material,
            quantity=quantity,
            coverage_m2=coverage,
            plank_length=plank_length,
            plank_width=plank_width,
            waste_rate=waste_rate,
            pieces=pieces,
            order_pieces=order_pieces,
            length_tolerance=tolerances["length_tolerance_mm"],
            width_tolerance=tolerances["width_tolerance_mm"],
            thickness_tolerance=tolerances["thickness_tolerance_mm"],
            warpage=tolerances["warpage_mm"],
            tongue_width=joint_fields["tongue_width_mm"],
            tongue_thickness=joint_fields["tongue_thickness_mm"],
            groove_depth=joint_fields["groove_depth_mm"],
            click_depth=joint_fields["click_depth_mm"],
            click_angle=joint_fields["click_angle_deg"],
            pattern_angle=pattern_angle,
            nosing=nosing,
            anti_slip_grooves=grooves,
            groove_spacing=spacing,
            parts=parts,
        )

    @staticmethod
    def _groove_sides(joint: str) -> tuple[str, ...]:
        if joint == "tongue":
            return ("top", "bottom")
        if joint == "click":
            return ALL_SIDES
        return ()

    def _parts(
        self,
        item_id: str,
        category: str,
        joint: str,
        plank_length: float,
        plank_width: float,
        order_pieces: int,
    ) -> tuple[Part, ...]:
        groove = self._groove_sides(joint)
        edge_band = EDGE_BAND_SIDES.get(category, ())
        chamfer = CHAMFER_SIDES.get(category, ())
        parts = [
            Part(
                f"{item_id}-plank",
                "plank",
                CATEGORY_SPEC[category]["label"],
                plank_length,
                plank_width,
                order_pieces,
                edge_band,
                chamfer,
                groove,
            )
        ]
        if category == "wall_panel":
            if plank_width <= STIFFENER_WIDTH_MM:
                raise DesignError(f"护墙板 {item_id} 的高度过小，放不下背衬加强条")
            parts.append(
                Part(
                    f"{item_id}-stiffener",
                    "stiffener",
                    "背衬加强条",
                    plank_length,
                    STIFFENER_WIDTH_MM,
                    order_pieces,
                    ("top", "bottom"),
                    (),
                    (),
                )
            )
        return tuple(parts)
