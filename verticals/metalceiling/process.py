"""金属吊顶/墙面工艺引擎：设计 → 展开尺寸、折弯线、冲孔与涂层面积。"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .model import (
    CATEGORY_SPEC,
    K_FACTOR,
    RADIUS_FACTOR,
    Bend,
    DesignError,
    Hole,
    Item,
    Material,
    Perforation,
    load_materials,
)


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


class MetalCeilingProcessEngine:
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
        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {item_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]
        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        quantity = int(raw["quantity"])
        if width <= 0 or height <= 0:
            raise DesignError(f"单件 {item_id} 的宽高必须为正")
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")
        coating = str(raw["coating"])
        if coating not in ("pvdf", "powder"):
            raise DesignError(f"单件 {item_id} 的涂层未知：{coating}")

        radius = float(raw.get("bend_radius_mm", RADIUS_FACTOR.get(material.kind, 1.0) * material.thickness))
        if radius <= 0:
            raise DesignError(f"单件 {item_id} 的折弯半径必须为正")
        bends = self._bends(raw.get("bends", []), item_id, radius, material.thickness, width, height)
        flat_width, flat_height = develop(width, height, [(bend.edge, bend.height, bend.angle) for bend in bends], radius, material.thickness)
        if flat_width <= 0 or flat_height <= 0:
            raise DesignError(f"单件 {item_id} 的展开尺寸不为正")

        offset_left = sum(bend.height - bend.deduction for bend in bends if bend.edge == "left")
        offset_bottom = sum(bend.height - bend.deduction for bend in bends if bend.edge == "bottom")
        perforation, holes = self._holes(raw, item_id, width, height, offset_left, offset_bottom)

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
                    bend.height - (radius + material.thickness)
                    if bend.edge in ("left", "bottom")
                    else (flat_width if bend.edge == "right" else flat_height) - (bend.height - (radius + material.thickness))
                ),
                axis="x" if bend.edge in ("left", "right") else "y",
            )
            for bend in bends
        )

        keel_spacing = float(raw["keel_spacing_mm"])
        if keel_spacing <= 0:
            raise DesignError(f"单件 {item_id} 的龙骨间距必须为正")
        weld_length = 0.0
        if CATEGORY_SPEC[category].get("welded"):
            weld_length = 4.0 * min((bend.height for bend in final_bends), default=0.0)

        coverage = 2.0 * flat_width * flat_height / 1_000_000.0
        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            material=material,
            quantity=quantity,
            width=width,
            height=height,
            coating=coating,
            radius=radius,
            flat_width=flat_width,
            flat_height=flat_height,
            bends=final_bends,
            holes=holes,
            perforation=perforation,
            keel_spacing=keel_spacing,
            weld_length_mm=weld_length,
            coating_area_m2=coverage,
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
                raise DesignError(f"单件 {item_id} 的折边高度必须为正")
            if not 0 < angle <= 180:
                raise DesignError(f"单件 {item_id} 的折弯角度必须在 (0, 180] 度")
            base = width if edge in ("left", "right") else height
            if flange >= base:
                raise DesignError(f"单件 {item_id} 的折边高度 {flange:g} 不小于主面尺寸 {base:g}")
            if flange <= radius + thickness:
                raise DesignError(f"单件 {item_id} 的折边高度 {flange:g} 必须大于折弯补偿 {radius + thickness:g}")
            allowance = _allowance(angle, radius, thickness)
            bends.append(Bend(raw["id"], edge, flange, angle, radius, allowance, 2 * (radius + thickness) - allowance, 0.0, "x" if edge in ("left", "right") else "y"))
        return bends

    def _holes(
        self,
        raw: Mapping[str, Any],
        item_id: str,
        width: float,
        height: float,
        offset_left: float,
        offset_bottom: float,
    ) -> tuple[Perforation | None, tuple[Hole, ...]]:
        holes: list[Hole] = []

        def add(x: float, y: float, diameter: float, kind: str) -> None:
            if diameter <= 0:
                raise DesignError(f"单件 {item_id} 的孔径必须为正")
            if x - diameter / 2 < -1e-9 or x + diameter / 2 > width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔超出主面横向范围")
            if y - diameter / 2 < -1e-9 or y + diameter / 2 > height + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔超出主面纵向范围")
            holes.append(Hole(f"H{len(holes) + 1}", x, y, diameter, kind))

        perforation = None
        payload = raw.get("perforation")
        if payload is not None:
            rows = int(payload["rows"])
            cols = int(payload["cols"])
            diameter = float(payload["diameter_mm"])
            margin = float(payload["margin_mm"])
            if rows < 1 or cols < 1:
                raise DesignError(f"单件 {item_id} 的冲孔行列数必须为正")
            if margin - diameter / 2 < 0:
                raise DesignError(f"单件 {item_id} 的冲孔边距小于孔半径")
            xs = [width / 2] if cols == 1 else [width - margin - (width - 2 * margin) * index / (cols - 1) for index in range(cols)]
            ys = [height / 2] if rows == 1 else [margin + (height - 2 * margin) * index / (rows - 1) for index in range(rows)]
            for x in xs:
                for y in ys:
                    add(x, y, diameter, "perforation")
            pitch_x = 0.0 if cols == 1 else (width - 2 * margin) / (cols - 1)
            pitch_y = 0.0 if rows == 1 else (height - 2 * margin) / (rows - 1)
            perforation = Perforation(rows, cols, diameter, margin, pitch_x, pitch_y)

        for raw_hole in raw.get("holes", []):
            add(float(raw_hole["x_mm"]), float(raw_hole["y_mm"]), float(raw_hole["diameter_mm"]), str(raw_hole.get("kind", "screw")))
        return perforation, tuple(holes)
