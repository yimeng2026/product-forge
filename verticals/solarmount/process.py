"""光伏支架工艺引擎：设计 → 构件下料、钢板件孔位与基础尺寸。

构件按品类组装：地面/屋顶/车棚/跟踪支架都有立柱与横梁，斜撑按角度与立柱高度折算
长度，跟踪支架另有一根回转轴，车棚棚顶按 2440×1220 标准板切成若干块。连接板与底板
的长宽由螺栓孔位（孔边距、孔间距）反推，孔位落在板内，供 DXF 与排版直接使用。
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .model import (
    CATEGORY_SPEC,
    CONCRETE_GRADES,
    SECTIONS,
    DesignError,
    Foundation,
    Hole,
    Item,
    LoadCase,
    Material,
    Part,
    load_case,
    load_materials,
    section_of,
)

ANCHOR_INSET_MM = 40.0
BASE_PLATE_MIN_LENGTH_MM = 240.0
BASE_PLATE_MIN_WIDTH_MM = 160.0
CANOPY_MAX_LENGTH_MM = 2400.0
CANOPY_MAX_WIDTH_MM = 1200.0
CANOPY_BEND_COUNT = 2
LOWER_BOUND = 1e-9


def _ceil(value: float) -> int:
    return int(math.ceil(round(float(value), 9)))


def brace_length(height_mm: float, angle_deg: float) -> float:
    """斜撑长度：立柱高度按倾角折算，L = H / sin θ。"""
    if height_mm <= 0 or not 0 < angle_deg < 90:
        raise DesignError("斜撑的立柱高度与倾角不合法")
    return round(height_mm / math.sin(math.radians(angle_deg)), 1)


def connector_plate_size(holes: int, edge: float, pitch: float) -> tuple[float, float]:
    """连接板长宽：由孔列数、孔边距与孔间距反推，保证孔都在板内。"""
    rows = 2 if holes >= 2 else 1
    cols = _ceil(holes / rows)
    return (cols - 1) * pitch + 2.0 * edge, (rows - 1) * pitch + 2.0 * edge


def base_plate_size(pitch: float, edge: float, post: str | None) -> tuple[float, float]:
    """底板长宽：不小于孔位反推尺寸，也不小于立柱截面的外包尺寸加安装边。"""
    length = max(pitch + 2.0 * edge, BASE_PLATE_MIN_LENGTH_MM)
    width = max(pitch + 2.0 * edge, BASE_PLATE_MIN_WIDTH_MM)
    if post:
        section = section_of(post)
        length = max(length, section.height + 2.0 * ANCHOR_INSET_MM)
        width = max(width, section.width + 2.0 * ANCHOR_INSET_MM)
    return length, width


class SolarMountProcessEngine:
    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Item]:
        materials = load_materials(design)
        loads = load_case(design)
        items: list[Item] = []
        seen: set[str] = set()
        for raw in design["items"]:
            item = self._item(raw, materials, loads)
            if item.id in seen:
                raise DesignError(f"单件编号重复：{item.id}")
            seen.add(item.id)
            items.append(item)
        if not items:
            raise DesignError("设计中没有单件")
        return items

    def _item(self, raw: Mapping[str, Any], materials: Mapping[str, Material], loads: LoadCase) -> Item:
        item_id = str(raw["id"])
        category = str(raw["category"])
        if category not in CATEGORY_SPEC:
            raise DesignError(f"单件 {item_id} 的品类未知：{category}")
        spec = CATEGORY_SPEC[category]
        members: Sequence[str] = spec["members"]

        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {item_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]

        quantity = int(raw["quantity"])
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")

        span = float(raw["span_mm"])
        height = float(raw["height_mm"])
        tilt = float(raw["tilt_deg"])
        module_length = float(raw["module_length_mm"])
        module_width = float(raw["module_width_mm"])
        modules_per_row = int(raw["modules_per_row"])
        rows = int(raw["rows"])
        beam_spacing = float(raw["beam_spacing_mm"])
        row_spacing = float(raw["row_spacing_mm"])
        foundation_spacing = float(raw["foundation_spacing_mm"])
        if min(span, height, module_length, module_width) <= 0:
            raise DesignError(f"单件 {item_id} 的跨度、高度与组件尺寸必须为正")
        if min(beam_spacing, row_spacing, foundation_spacing) <= 0:
            raise DesignError(f"单件 {item_id} 的间距必须为正")
        if not 0.0 <= tilt <= 60.0:
            raise DesignError(f"单件 {item_id} 的倾角必须在 0 到 60 度之间")
        if not 1 <= rows <= 6:
            raise DesignError(f"单件 {item_id} 的排数必须在 1 到 6 之间")
        if not 1 <= modules_per_row <= 80:
            raise DesignError(f"单件 {item_id} 的每排组件数必须在 1 到 80 之间")

        bolt_diameter = float(raw["bolt_diameter_mm"])
        connector_holes = int(raw["connector_holes"])
        hole_edge = float(raw["hole_edge_mm"])
        hole_pitch = float(raw["hole_pitch_mm"])
        if bolt_diameter <= 0:
            raise DesignError(f"单件 {item_id} 的螺栓直径必须为正")
        if not 2 <= connector_holes <= 12:
            raise DesignError(f"单件 {item_id} 的连接孔数必须在 2 到 12 之间")
        if hole_edge <= 0 or hole_pitch <= 0:
            raise DesignError(f"单件 {item_id} 的孔边距与孔间距必须为正")

        brace_angle = float(raw["brace_angle_deg"])
        if not 15.0 <= brace_angle <= 75.0:
            raise DesignError(f"单件 {item_id} 的斜撑角度必须在 15 到 75 度之间")

        zinc_um = float(raw["zinc_um"])
        if zinc_um < 0:
            raise DesignError(f"单件 {item_id} 的镀锌层厚度不能为负")

        sections = self._sections(raw.get("sections") or {}, item_id, members, material)
        foundation = self._foundation(raw.get("foundation"), item_id, category)

        parts = self._parts(
            item_id=item_id,
            members=members,
            material=material,
            sections=sections,
            rows=rows,
            span=span,
            height=height,
            module_length=module_length,
            beam_spacing=beam_spacing,
            bolt_diameter=bolt_diameter,
            connector_holes=connector_holes,
            hole_edge=hole_edge,
            hole_pitch=hole_pitch,
            brace_angle=brace_angle,
        )

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            material=material,
            quantity=quantity,
            span=span,
            height=height,
            tilt=tilt,
            module_length=module_length,
            module_width=module_width,
            modules_per_row=modules_per_row,
            rows=rows,
            beam_spacing=beam_spacing,
            row_spacing=row_spacing,
            foundation_spacing=foundation_spacing,
            bolt_diameter=bolt_diameter,
            connector_holes=connector_holes,
            hole_edge=hole_edge,
            hole_pitch=hole_pitch,
            brace_angle=brace_angle,
            zinc_um=zinc_um,
            sections=sections,
            parts=parts,
            foundation=foundation,
            loads=loads,
        )

    @staticmethod
    def _sections(
        raw: Mapping[str, Any], item_id: str, members: Sequence[str], material: Material
    ) -> dict[str, str]:
        sections: dict[str, str] = {}
        for key in ("post", "beam", "brace", "tube"):
            if key not in members:
                continue
            value = raw.get(key)
            if value is None:
                raise DesignError(f"单件 {item_id} 的 {key} 构件缺少型钢规格")
            section_key = str(value)
            if section_key not in SECTIONS:
                raise DesignError(f"单件 {item_id} 的 {key} 型钢规格未知：{section_key}")
            section = section_of(section_key)
            if material.is_aluminum and not section.is_aluminum:
                raise DesignError(f"单件 {item_id} 的材料为铝，{key} 必须选铝型材（AL 开头）")
            if not material.is_aluminum and section.is_aluminum:
                raise DesignError(f"单件 {item_id} 的材料为钢，{key} 不能选铝型材")
            sections[key] = section_key
        for key in raw:
            if key not in ("post", "beam", "brace", "tube"):
                raise DesignError(f"单件 {item_id} 的型钢字段未知：{key}")
        return sections

    @staticmethod
    def _foundation(raw: Mapping[str, Any] | None, item_id: str, category: str) -> Foundation | None:
        required = bool(CATEGORY_SPEC[category]["foundation"])
        if raw is None:
            if required:
                raise DesignError(f"单件 {item_id} 的品类 {category} 必须给出混凝土基础")
            return None
        if not required:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不配混凝土基础")
        foundation = Foundation(
            length=float(raw["length_mm"]),
            width=float(raw["width_mm"]),
            depth=float(raw["depth_mm"]),
            grade=str(raw["grade"]),
        )
        if min(foundation.length, foundation.width, foundation.depth) <= 0:
            raise DesignError(f"单件 {item_id} 的基础尺寸必须为正")
        if foundation.grade not in CONCRETE_GRADES:
            raise DesignError(f"单件 {item_id} 的基础混凝土强度等级未知：{foundation.grade}")
        return foundation

    def _parts(
        self,
        *,
        item_id: str,
        members: Sequence[str],
        material: Material,
        sections: Mapping[str, str],
        rows: int,
        span: float,
        height: float,
        module_length: float,
        beam_spacing: float,
        bolt_diameter: float,
        connector_holes: int,
        hole_edge: float,
        hole_pitch: float,
        brace_angle: float,
    ) -> tuple[Part, ...]:
        post_count = 2 * (rows + 1) if "post" in members else 0
        beam_count = rows + 1 if "beam" in members else 0
        brace_count = post_count if post_count else (beam_count if beam_count else 2)
        if post_count:
            connector_quantity = post_count
        elif beam_count:
            connector_quantity = beam_count * 2
        else:
            connector_quantity = 2

        parts: list[Part] = []
        if "post" in sections:
            section = section_of(sections["post"])
            parts.append(
                Part(
                    id=f"{item_id}-POST",
                    key="post",
                    role="立柱",
                    kind="profile",
                    length=height,
                    width=section.width,
                    thickness=section.thickness,
                    quantity=post_count,
                    density=section.density_kg_m3,
                    section=sections["post"],
                )
            )
        if "beam" in sections:
            section = section_of(sections["beam"])
            parts.append(
                Part(
                    id=f"{item_id}-BEAM",
                    key="beam",
                    role="横梁",
                    kind="profile",
                    length=span,
                    width=section.width,
                    thickness=section.thickness,
                    quantity=beam_count,
                    density=section.density_kg_m3,
                    section=sections["beam"],
                )
            )
        if "brace" in sections:
            section = section_of(sections["brace"])
            parts.append(
                Part(
                    id=f"{item_id}-BRACE",
                    key="brace",
                    role="斜撑",
                    kind="profile",
                    length=brace_length(height, brace_angle),
                    width=section.width,
                    thickness=section.thickness,
                    quantity=brace_count,
                    density=section.density_kg_m3,
                    section=sections["brace"],
                )
            )
        if "tube" in sections:
            section = section_of(sections["tube"])
            parts.append(
                Part(
                    id=f"{item_id}-TUBE",
                    key="tube",
                    role="回转轴",
                    kind="profile",
                    length=span,
                    width=section.width,
                    thickness=section.thickness,
                    quantity=1,
                    density=section.density_kg_m3,
                    section=sections["tube"],
                )
            )

        if "connector" in members:
            length, width = connector_plate_size(connector_holes, hole_edge, hole_pitch)
            holes = self._grid_holes(
                f"{item_id}-CONN", length, width, bolt_diameter, hole_edge, hole_pitch, connector_holes, "bolt"
            )
            parts.append(
                Part(
                    id=f"{item_id}-CONN",
                    key="connector",
                    role="连接板",
                    kind="plate",
                    length=length,
                    width=width,
                    thickness=material.thickness,
                    quantity=connector_quantity,
                    density=material.density,
                    holes=holes,
                )
            )

        if "base_plate" in members:
            length, width = base_plate_size(hole_pitch, hole_edge, sections.get("post"))
            holes = self._corner_holes(f"{item_id}-BASE", length, width, bolt_diameter, hole_edge, "anchor")
            parts.append(
                Part(
                    id=f"{item_id}-BASE",
                    key="base_plate",
                    role="底板",
                    kind="plate",
                    length=length,
                    width=width,
                    thickness=material.thickness,
                    quantity=post_count if post_count else 1,
                    density=material.density,
                    holes=holes,
                )
            )

        if "canopy" in members:
            depth = rows * module_length
            along = max(1, _ceil(span / CANOPY_MAX_LENGTH_MM))
            across = max(1, _ceil(depth / CANOPY_MAX_WIDTH_MM))
            parts.append(
                Part(
                    id=f"{item_id}-CANOPY",
                    key="canopy",
                    role="棚顶",
                    kind="plate",
                    length=span / along,
                    width=depth / across,
                    thickness=material.thickness,
                    quantity=along * across,
                    density=material.density,
                    bend_count=CANOPY_BEND_COUNT,
                )
            )

        if not parts:
            raise DesignError(f"单件 {item_id} 的品类没有可下料的构件")
        return tuple(parts)

    @staticmethod
    def _grid_holes(
        part_id: str,
        length: float,
        width: float,
        diameter: float,
        edge: float,
        pitch: float,
        count: int,
        kind: str,
    ) -> tuple[Hole, ...]:
        rows = 2 if count >= 2 else 1
        cols = _ceil(count / rows)
        holes: list[Hole] = []
        for column in range(cols):
            for row in range(rows):
                if len(holes) >= count:
                    break
                holes.append(
                    Hole(
                        id=f"H{len(holes) + 1}",
                        part_id=part_id,
                        x=edge + column * pitch,
                        y=edge + row * pitch,
                        diameter=diameter,
                        kind=kind,
                    )
                )
        for hole in holes:
            if hole.x - hole.radius < -LOWER_BOUND or hole.x + hole.radius > length + LOWER_BOUND:
                raise DesignError(f"连接板 {part_id} 的孔 {hole.id} 超出板宽")
            if hole.y - hole.radius < -LOWER_BOUND or hole.y + hole.radius > width + LOWER_BOUND:
                raise DesignError(f"连接板 {part_id} 的孔 {hole.id} 超出板高")
        return tuple(holes)

    @staticmethod
    def _corner_holes(
        part_id: str, length: float, width: float, diameter: float, edge: float, kind: str
    ) -> tuple[Hole, ...]:
        positions = (
            (edge, edge),
            (length - edge, edge),
            (edge, width - edge),
            (length - edge, width - edge),
        )
        holes = tuple(
            Hole(id=f"H{index + 1}", part_id=part_id, x=x, y=y, diameter=diameter, kind=kind)
            for index, (x, y) in enumerate(positions)
        )
        for hole in holes:
            if hole.x - hole.radius < -LOWER_BOUND or hole.x + hole.radius > length + LOWER_BOUND:
                raise DesignError(f"底板 {part_id} 的孔 {hole.id} 超出板宽")
            if hole.y - hole.radius < -LOWER_BOUND or hole.y + hole.radius > width + LOWER_BOUND:
                raise DesignError(f"底板 {part_id} 的孔 {hole.id} 超出板高")
        return holes
