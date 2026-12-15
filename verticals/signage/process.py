"""标识/亚克力工艺引擎：设计 → 单件（展开尺寸、孔位、雕刻、UV、LED 槽）。"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .model import K_FACTOR, RADIUS_FACTOR, Bend, DesignError, Hole, Item, LedChannel, Material, load_materials


def _allowance(angle: float, radius: float, thickness: float) -> float:
    return math.radians(angle) * (radius + K_FACTOR * thickness)


def develop(width: float, height: float, bends: Sequence[tuple[str, float, float]], radius: float, thickness: float) -> tuple[float, float]:
    flat_width, flat_height = width, height
    for edge, flange, angle in bends:
        deduction = 2 * (radius + thickness) - _allowance(angle, radius, thickness)
        if edge in ("left", "right"):
            flat_width += flange - deduction
        else:
            flat_height += flange - deduction
    return flat_width, flat_height


class SignageProcessEngine:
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

    def _item(self, raw: Mapping[str, Any], materials: Mapping[str, Material]) -> Item:
        item_id = str(raw["id"])
        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {item_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]
        thickness = material.thickness
        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        quantity = int(raw["quantity"])
        if width <= 0 or height <= 0:
            raise DesignError(f"单件 {item_id} 的宽高必须为正")
        if quantity < 1:
            raise DesignError(f"单件 {item_id} 的数量必须为正整数")

        radius = float(raw.get("bend_radius_mm", RADIUS_FACTOR.get(material.kind, 1.0) * thickness))
        if radius <= 0:
            raise DesignError(f"单件 {item_id} 的折弯半径必须为正")
        bends = self._bends(raw.get("bends", []), item_id, radius, thickness, width, height)
        flat_width, flat_height = develop(width, height, [(b.edge, b.height, b.angle) for b in bends], radius, thickness)
        if flat_width <= 0 or flat_height <= 0:
            raise DesignError(f"单件 {item_id} 的展开尺寸不为正")

        offset_left = sum(bend.height - bend.deduction for bend in bends if bend.edge == "left")
        offset_bottom = sum(bend.height - bend.deduction for bend in bends if bend.edge == "bottom")
        holes = self._holes(raw.get("holes", []), item_id, width, height, offset_left, offset_bottom)

        final_bends = tuple(
            Bend(
                id=bend.id,
                edge=bend.edge,
                height=bend.height,
                angle=bend.angle,
                radius=radius,
                allowance=bend.allowance,
                deduction=bend.deduction,
                line_offset=(
                    bend.height - (radius + thickness)
                    if bend.edge in ("left", "bottom")
                    else (flat_width if bend.edge == "right" else flat_height) - (bend.height - (radius + thickness))
                ),
                axis="x" if bend.edge in ("left", "right") else "y",
            )
            for bend in bends
        )

        led = self._led(raw.get("led"), item_id)
        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=str(raw.get("category", "")),
            material=material,
            quantity=quantity,
            width=width,
            height=height,
            text_height=float(raw.get("text_height_mm", 0.0)),
            stroke_width=float(raw.get("stroke_width_mm", 0.0)),
            engrave_depth=float(raw.get("engrave_depth_mm", 0.0)),
            engrave_length=float(raw.get("engrave_length_mm", 0.0)),
            uv_area_m2=float(raw.get("uv_area_m2", 0.0)),
            glue_length_mm=float(raw.get("glue_length_mm", 0.0)),
            radius=radius,
            flat_width=flat_width,
            flat_height=flat_height,
            bends=final_bends,
            holes=holes,
            led=led,
        )

    def _bends(self, raw_bends: Sequence[Mapping[str, Any]], item_id: str, radius: float, thickness: float, width: float, height: float) -> list[Bend]:
        bends: list[Bend] = []
        used: set[str] = set()
        seen: set[str] = set()
        for raw in raw_bends:
            edge = str(raw["edge"])
            if edge not in ("left", "right", "top", "bottom"):
                raise DesignError(f"单件 {item_id} 的折弯边向非法：{edge}")
            if edge in used:
                raise DesignError(f"单件 {item_id} 的 {edge} 边有多个折弯，当前只支持每边一条")
            used.add(edge)
            if raw["id"] in seen:
                raise DesignError(f"单件 {item_id} 的折弯编号重复：{raw['id']}")
            seen.add(raw["id"])
            flange = float(raw["height_mm"])
            angle = float(raw.get("angle_deg", 90.0))
            if flange <= 0:
                raise DesignError(f"单件 {item_id} 的折弯高度必须为正")
            if not 0 < angle <= 180:
                raise DesignError(f"单件 {item_id} 的折弯角度必须在 (0, 180] 度")
            base = width if edge in ("left", "right") else height
            if flange >= base:
                raise DesignError(f"单件 {item_id} 的折弯高度 {flange:g} 不小于主面尺寸 {base:g}")
            if flange <= radius + thickness:
                raise DesignError(
                    f"单件 {item_id} 的折弯高度 {flange:g} 必须大于折弯补偿 {radius + thickness:g}，否则折弯线落在展开图外"
                )
            allowance = _allowance(angle, radius, thickness)
            bends.append(
                Bend(raw["id"], edge, flange, angle, radius, allowance, 2 * (radius + thickness) - allowance, 0.0, "x" if edge in ("left", "right") else "y")
            )
        return bends

    def _holes(
        self,
        raw_holes: Sequence[Mapping[str, Any]],
        item_id: str,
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
                raise DesignError(f"单件 {item_id} 的孔编号重复：{hole_id}")
            seen.add(hole_id)
            diameter = float(raw["diameter_mm"])
            if diameter <= 0:
                raise DesignError(f"单件 {item_id} 的孔 {hole_id} 直径必须为正")
            x = float(raw["x_mm"])
            y = float(raw["y_mm"])
            radius = diameter / 2
            if x - radius < 0 or x + radius > width or y - radius < 0 or y + radius > height:
                raise DesignError(f"单件 {item_id} 的孔 {hole_id} 超出主面范围")
            holes.append(Hole(hole_id, x, y, diameter, x + offset_left, y + offset_bottom))
        return tuple(holes)

    def _led(self, raw: Mapping[str, Any] | None, item_id: str) -> LedChannel | None:
        if raw is None:
            return None
        count = int(raw["count"])
        width = float(raw["channel_width_mm"])
        depth = float(raw["channel_depth_mm"])
        if count < 0:
            raise DesignError(f"单件 {item_id} 的 LED 数量不能为负")
        if width <= 0 or depth <= 0:
            raise DesignError(f"单件 {item_id} 的 LED 槽宽深必须为正")
        return LedChannel(count, width, depth)
