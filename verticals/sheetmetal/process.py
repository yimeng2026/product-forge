"""钣金工艺引擎：设计 JSON → 零件（展开尺寸、折弯线、孔位、切割长度、重量）。"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .model import K_FACTOR, DesignError, Bend, Hole, Material, Part, load_materials


def _bend_allowance(angle: float, radius: float, thickness: float) -> float:
    return math.radians(angle) * (radius + K_FACTOR * thickness)


def develop(width: float, height: float, bends: Sequence[tuple[str, float, float]], radius: float, thickness: float) -> tuple[float, float]:
    """按翻边计算展开尺寸：flat = 主面 + Σ(翻边高 − 折弯扣除)。"""
    flat_width, flat_height = width, height
    for edge, flange, angle in bends:
        allowance = _bend_allowance(angle, radius, thickness)
        deduction = 2 * (radius + thickness) - allowance
        if edge in ("left", "right"):
            flat_width += flange - deduction
        else:
            flat_height += flange - deduction
    return flat_width, flat_height


class SheetMetalProcessEngine:
    """把设计里的零件展开为可制造的板件。"""

    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Part]:
        materials = load_materials(design)
        parts: list[Part] = []
        seen: set[str] = set()
        for raw in design["parts"]:
            part = self._part(raw, materials)
            if part.id in seen:
                raise DesignError(f"零件编号重复：{part.id}")
            seen.add(part.id)
            parts.append(part)
        if not parts:
            raise DesignError("设计中没有零件")
        return parts

    def _part(self, raw: Mapping[str, Any], materials: Mapping[str, Material]) -> Part:
        part_id = str(raw["id"])
        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"零件 {part_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]
        thickness = material.thickness
        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        quantity = int(raw["quantity"])
        if width <= 0 or height <= 0:
            raise DesignError(f"零件 {part_id} 的宽高必须为正")
        if quantity < 1:
            raise DesignError(f"零件 {part_id} 的数量必须为正整数")
        finish = str(raw.get("finish", "none"))
        weld_length = float(raw.get("weld_length_mm", 0.0))
        if weld_length < 0:
            raise DesignError(f"零件 {part_id} 的焊接长度不能为负")

        radius = float(raw.get("bend_radius_mm", material.bend_radius_factor * thickness))
        if radius <= 0:
            raise DesignError(f"零件 {part_id} 的折弯半径必须为正")

        bends = self._bends(raw.get("bends", []), part_id, radius, thickness, width, height)
        flat_width, flat_height = develop(
            width, height, [(b.edge, b.height, b.angle) for b in bends], radius, thickness
        )
        if flat_width <= 0 or flat_height <= 0:
            raise DesignError(f"零件 {part_id} 的展开尺寸不为正，检查翻边高度")

        offset_left = sum(b.height - b.deduction for b in bends if b.edge == "left")
        offset_bottom = sum(b.height - b.deduction for b in bends if b.edge == "bottom")
        holes = self._holes(raw.get("holes", []), part_id, width, height, offset_left, offset_bottom)

        final_bends = tuple(
            Bend(
                id=bend.id,
                edge=bend.edge,
                height=bend.height,
                angle=bend.angle,
                radius=radius,
                allowance=bend.allowance,
                setback=bend.setback,
                deduction=bend.deduction,
                line_offset=(
                    bend.height - bend.setback
                    if bend.edge in ("left", "bottom")
                    else (flat_width if bend.edge == "right" else flat_height) - (bend.height - bend.setback)
                ),
                axis="x" if bend.edge in ("left", "right") else "y",
            )
            for bend in bends
        )

        return Part(
            id=part_id,
            name=str(raw["name"]),
            category=str(raw.get("category", "")),
            material=material,
            quantity=quantity,
            width=width,
            height=height,
            thickness=thickness,
            radius=radius,
            flat_width=flat_width,
            flat_height=flat_height,
            bends=final_bends,
            holes=holes,
            weld_length_mm=weld_length,
            finish=finish,
        )

    def _bends(
        self,
        raw_bends: Sequence[Mapping[str, Any]],
        part_id: str,
        radius: float,
        thickness: float,
        width: float,
        height: float,
    ) -> list[Bend]:
        bends: list[Bend] = []
        used: set[str] = set()
        seen_ids: set[str] = set()
        for raw in raw_bends:
            edge = str(raw["edge"])
            if edge not in ("left", "right", "top", "bottom"):
                raise DesignError(f"零件 {part_id} 的折弯 {raw['id']} 边向非法：{edge}")
            if edge in used:
                raise DesignError(f"零件 {part_id} 的 {edge} 边有多个折弯，当前只支持每边一条")
            used.add(edge)
            if raw["id"] in seen_ids:
                raise DesignError(f"零件 {part_id} 的折弯编号重复：{raw['id']}")
            seen_ids.add(raw["id"])
            flange = float(raw["height_mm"])
            angle = float(raw.get("angle_deg", 90.0))
            if flange <= 0:
                raise DesignError(f"零件 {part_id} 的翻边高度必须为正")
            if not 0 < angle <= 180:
                raise DesignError(f"零件 {part_id} 的折弯角度必须在 (0, 180] 度")
            base = width if edge in ("left", "right") else height
            if flange >= base:
                raise DesignError(f"零件 {part_id} 的翻边高 {flange:g} 不小于主面尺寸 {base:g}")
            allowance = _bend_allowance(angle, radius, thickness)
            setback = radius + thickness
            bends.append(
                Bend(
                    id=str(raw["id"]),
                    edge=edge,
                    height=flange,
                    angle=angle,
                    radius=radius,
                    allowance=allowance,
                    setback=setback,
                    deduction=2 * setback - allowance,
                    line_offset=0.0,
                    axis="x" if edge in ("left", "right") else "y",
                )
            )
        return bends

    def _holes(
        self,
        raw_holes: Sequence[Mapping[str, Any]],
        part_id: str,
        width: float,
        height: float,
        offset_left: float,
        offset_bottom: float,
    ) -> tuple[Hole, ...]:
        holes: list[Hole] = []
        seen: set[str] = set()
        for raw in raw_holes:
            hole_id = str(raw["id"])
            if hole_id in seen:
                raise DesignError(f"零件 {part_id} 的孔编号重复：{hole_id}")
            seen.add(hole_id)
            shape = str(raw.get("shape", "round"))
            x = float(raw["x_mm"])
            y = float(raw["y_mm"])
            if shape == "round":
                diameter = float(raw["diameter_mm"])
                if diameter <= 0:
                    raise DesignError(f"零件 {part_id} 的孔 {hole_id} 直径必须为正")
                hole = Hole(hole_id, x, y, "round", diameter, None, None, x + offset_left, y + offset_bottom)
            elif shape == "slot":
                length = float(raw["length_mm"])
                slot_width = float(raw["width_mm"])
                if slot_width <= 0 or length <= slot_width:
                    raise DesignError(f"零件 {part_id} 的腰形孔 {hole_id} 需要 0 < 宽 < 长")
                hole = Hole(hole_id, x, y, "slot", None, length, slot_width, x + offset_left, y + offset_bottom)
            else:
                raise DesignError(f"零件 {part_id} 的孔 {hole_id} 形状非法：{shape}")
            radius = hole.radius
            if x - radius < 0 or x + radius > width or y - radius < 0 or y + radius > height:
                raise DesignError(f"零件 {part_id} 的孔 {hole_id} 超出主面范围")
            holes.append(hole)
        return tuple(holes)
