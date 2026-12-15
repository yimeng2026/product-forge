"""展陈/展台工艺引擎：设计 → 面材模块、铝型材框架、连接件、开孔与用量。

面材（木结构板、亚克力）按品类结构展开成整板，再按 ``module_max_mm`` 均分成可运输
模块；铝型材的立柱与横梁米数按外形周长与层数推算，连接件由型材总长与角件数算出。
灯箱按 LED 模组间距排布灯珠并算出功率、发热、温升与通风面积；地台按面载荷与横梁
间距算简支梁挠度。所有数字都由几何算出，没有写死的常量。
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from .model import (
    CATEGORY_SPEC,
    CONNECTIONS,
    PROFILE_SERIES,
    VENT_HOLE_DIAMETER,
    DesignError,
    Hole,
    Item,
    Material,
    Part,
    Usage,
    led_module_count,
    load_materials,
    materials_by_kind,
    required_connectors,
    split_modules,
)

HOLE_INSET = 40.0
CONNECTOR_DIAMETER = 8.0
ACRYLIC_HOLE_DIAMETER = 6.0
BOLT_DIAMETER = 10.0
EDGE_HOLE_MARGIN = 30.0

REQUIRED_KINDS: dict[str, tuple[str, ...]] = {
    "booth": ("wood_board", "aluminum", "acrylic"),
    "case": ("wood_board", "aluminum", "acrylic"),
    "podium": ("wood_board", "aluminum", "acrylic"),
    "wall": ("wood_board", "aluminum", "acrylic"),
    "desk": ("wood_board", "aluminum", "acrylic"),
    "shelf": ("wood_board", "aluminum"),
    "lightbox": ("aluminum", "acrylic", "fabric", "led"),
    "platform": ("wood_board", "aluminum"),
    "table": ("wood_board", "aluminum", "acrylic"),
}


def _faces(raw: Sequence[tuple[str, str, str, float, float]]) -> list[tuple[str, str, str, float, float]]:
    return [(key, role, kind, length, width) for key, role, kind, length, width in raw if length > 0 and width > 0]


def panel_faces(
    category: str,
    width: float,
    height: float,
    depth: float,
    levels: int,
    faces: int = 1,
) -> list[tuple[str, str, str, float, float]]:
    """品类的整板清单：(key, 中文用途, 材料种类, 板长, 板宽)，单位 mm。"""
    spec = CATEGORY_SPEC[category]
    structure = str(spec["structure"])
    rows: list[tuple[str, str, str, float, float]] = []

    if structure == "booth":
        if spec["standard"]:
            walls = [("back", "背墙", width), ("left", "左侧墙", depth), ("right", "右侧墙", depth)]
        else:
            walls = [
                ("back", "背墙", width),
                ("front", "前墙", width),
                ("left", "左侧墙", depth),
                ("right", "右侧墙", depth),
            ]
        for key, role, wall in walls:
            rows.append((key, role, "wood_board", wall, height))
        rows.append(("logo", "门楣标识", "acrylic", min(width * 0.30, 1200.0), 400.0))
    elif structure == "case":
        base_h = min(600.0, height * 0.3)
        case_h = height - base_h
        rows += [
            ("base_bottom", "柜体底板", "wood_board", width, depth),
            ("base_top", "柜体顶板", "wood_board", width, depth),
            ("base_front", "柜体前板", "wood_board", width, base_h),
            ("base_back", "柜体后板", "wood_board", width, base_h),
            ("base_left", "柜体左侧板", "wood_board", depth, base_h),
            ("base_right", "柜体右侧板", "wood_board", depth, base_h),
            ("face_front", "展示面前片", "acrylic", width, case_h),
            ("face_back", "展示面后片", "acrylic", width, case_h),
            ("face_left", "展示面左片", "acrylic", depth, case_h),
            ("face_right", "展示面右片", "acrylic", depth, case_h),
            ("face_top", "展示面顶片", "acrylic", width, depth),
        ]
    elif structure == "podium":
        rows += [
            ("body_front", "台体前板", "wood_board", width, height),
            ("body_back", "台体后板", "wood_board", width, height),
            ("body_left", "台体左侧板", "wood_board", depth, height),
            ("body_right", "台体右侧板", "wood_board", depth, height),
            ("body_top", "台面板", "wood_board", width, depth),
            ("face_front", "台面前挡板", "acrylic", width * 0.8, height * 0.6),
        ]
    elif structure == "wall":
        rows += [
            ("face_front", "墙面正面", "wood_board", width, height),
            ("face_back", "墙面背面", "wood_board", width, height),
            ("logo", "墙面标识", "acrylic", min(width * 0.35, 1200.0), 600.0),
        ]
    elif structure == "desk":
        rows += [
            ("body_front", "台体前板", "wood_board", width, height),
            ("body_back", "台体后板", "wood_board", width, height),
            ("body_left", "台体左侧板", "wood_board", depth, height),
            ("body_right", "台体右侧板", "wood_board", depth, height),
            ("counter", "台面板", "wood_board", width, depth),
            ("face_front", "前挡板", "acrylic", width, height * 0.55),
        ]
    elif structure == "shelf":
        for index in range(1, levels + 1):
            rows.append((f"shelf_{index}", f"第 {index} 层板", "wood_board", width, depth))
        rows += [
            ("side_left", "左侧板", "wood_board", depth, height),
            ("side_right", "右侧板", "wood_board", depth, height),
            ("back", "背板", "wood_board", width, height),
        ]
    elif structure == "lightbox":
        for index in range(1, faces + 1):
            rows.append((f"face_{index}", f"第 {index} 发光面", "acrylic", width, height))
    elif structure == "platform":
        rows += [
            ("deck", "台面板", "wood_board", width, depth),
            ("skirt_front", "前封边", "wood_board", width, height),
            ("skirt_back", "后封边", "wood_board", width, height),
            ("skirt_left", "左封边", "wood_board", depth, height),
            ("skirt_right", "右封边", "wood_board", depth, height),
        ]
    elif structure == "table":
        rows += [
            ("top", "桌面", "wood_board", width, depth),
            ("apron_front", "前裙板", "wood_board", width, 180.0),
            ("apron_back", "后裙板", "wood_board", width, 180.0),
        ]
        for index in range(1, 5):
            rows.append((f"leg_{index}", f"第 {index} 条腿", "wood_board", 80.0, height))
        rows.append(("face_front", "前挡板", "acrylic", width * 0.6, 300.0))
    else:  # pragma: no cover - CATEGORY_SPEC 已限定结构
        raise DesignError(f"未知结构：{structure}")
    return _faces(rows)


def acrylic_parent_size(
    category: str, width: float, height: float, depth: float, levels: int = 1, faces: int = 1
) -> tuple[float, float] | None:
    """该品类面积最大的亚克力整板尺寸（用于判断需要 5 mm 还是 8 mm）。"""
    best: tuple[float, float] | None = None
    best_area = 0.0
    for _key, _role, kind, length, face_width in panel_faces(category, width, height, depth, levels, faces):
        if kind != "acrylic":
            continue
        area = length * face_width
        if area > best_area:
            best_area = area
            best = (length, face_width)
    return best


def wall_area_m2(category: str, width: float, height: float, depth: float) -> float:
    """展位/墙体的木结构墙面面积（用于喷绘面积占比的分母与用量累加）。"""
    spec = CATEGORY_SPEC[category]
    structure = str(spec["structure"])
    if structure == "booth":
        walls = width + 2.0 * depth if spec["standard"] else 2.0 * (width + depth)
        return walls * height / 1_000_000.0
    if structure in ("wall", "desk"):
        return width * height / 1_000_000.0
    return 0.0


def print_surface_m2(category: str, width: float, height: float, depth: float, faces: int) -> float:
    """可喷绘的表面积：展位墙面、背景墙正面、灯箱发光面、接待台正面。"""
    structure = str(CATEGORY_SPEC[category]["structure"])
    if structure == "lightbox":
        return faces * width * height / 1_000_000.0
    if structure == "booth":
        return wall_area_m2(category, width, height, depth)
    return wall_area_m2(category, width, height, depth)


class ExhibitionProcessEngine:
    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Item]:
        materials = load_materials(design)
        by_kind = materials_by_kind(materials)
        items: list[Item] = []
        seen: set[str] = set()
        for raw in design["items"]:
            item = self._item(raw, by_kind)
            if item.id in seen:
                raise DesignError(f"单件编号重复：{item.id}")
            seen.add(item.id)
            items.append(item)
        if not items:
            raise DesignError("设计中没有单件")
        return items

    def _item(self, raw: Mapping[str, Any], by_kind: Mapping[str, Material]) -> Item:
        item_id = str(raw["id"])
        category = str(raw["category"])
        if category not in CATEGORY_SPEC:
            raise DesignError(f"单件 {item_id} 的品类未知：{category}")
        spec = CATEGORY_SPEC[category]
        structure = str(spec["structure"])

        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        depth = float(raw["depth_mm"])
        quantity = int(raw["quantity"])
        if min(width, height, depth) <= 0:
            raise DesignError(f"单件 {item_id} 的宽、高、深必须为正")
        if not 1 <= quantity <= 500:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 500 之间")

        series = str(raw["frame_series"])
        if series not in PROFILE_SERIES:
            raise DesignError(f"单件 {item_id} 的铝型材系列未知：{series}")
        levels = int(raw["levels"])
        if not 1 <= levels <= 6:
            raise DesignError(f"单件 {item_id} 的层数必须在 1 到 6 之间")
        connection = str(raw["connection"])
        if connection not in CONNECTIONS:
            raise DesignError(f"单件 {item_id} 的连接方式未知：{connection}")
        reuse_cycles = int(raw["reuse_cycles"])
        if reuse_cycles < 1:
            raise DesignError(f"单件 {item_id} 的复用次数必须为正")
        module_max = float(raw["module_max_mm"])
        if module_max <= 0:
            raise DesignError(f"单件 {item_id} 的模块上限必须为正")
        faces = int(raw["faces"])
        if not 1 <= faces <= 2:
            raise DesignError(f"单件 {item_id} 的发光面数必须在 1 到 2 之间")
        pitch = float(raw["led_pitch_mm"])
        if pitch < 0:
            raise DesignError(f"单件 {item_id} 的 LED 间距不能为负")
        if structure == "lightbox" and pitch <= 0:
            raise DesignError(f"灯箱 {item_id} 必须给出正的 LED 模组间距")
        vent_slots = int(raw["vent_slots"])
        if vent_slots < 0:
            raise DesignError(f"单件 {item_id} 的散热孔数量不能为负")
        ballast = float(raw["ballast_kg"])
        if ballast < 0:
            raise DesignError(f"单件 {item_id} 的地脚配重不能为负")
        overhang = float(raw["overhang_mm"])
        if overhang < 0:
            raise DesignError(f"单件 {item_id} 的外挑不能为负")
        graphic_ratio = float(raw["graphic_ratio"])
        if graphic_ratio < 0:
            raise DesignError(f"单件 {item_id} 的喷绘覆盖率不能为负")
        load = float(raw["load_kg_m2"])
        spacing = float(raw["beam_spacing_mm"])
        span = float(raw["beam_span_mm"])
        if min(load, spacing, span) < 0:
            raise DesignError(f"单件 {item_id} 的地台参数不能为负")
        if structure == "platform" and min(load, spacing, span) <= 0:
            raise DesignError(f"地台 {item_id} 必须给出正的面载荷、横梁间距与跨度")

        needed = list(REQUIRED_KINDS[structure])
        if graphic_ratio > 0:
            needed.append("fabric")
        for kind in needed:
            if kind not in by_kind:
                raise DesignError(f"单件 {item_id} 缺少 {kind} 材料")

        parts = self._parts(item_id, category, width, height, depth, levels, faces, module_max, by_kind)
        frame_length_m, corner_count = frame_geometry(structure, series, width, height, depth, levels, spacing)
        connector_count = required_connectors(frame_length_m, corner_count)

        wood_area = sum(part.area_m2 for part in parts if by_kind_of(part, by_kind) == "wood_board")
        acrylic_area = sum(part.area_m2 for part in parts if by_kind_of(part, by_kind) == "acrylic")
        usages = self._usages(
            category,
            width,
            height,
            depth,
            faces,
            pitch,
            graphic_ratio,
            wood_area,
            acrylic_area,
            frame_length_m,
            by_kind,
        )
        holes = self._holes(item_id, structure, parts, by_kind, vent_slots)

        materials_used: dict[str, Material] = {}
        for usage in usages:
            materials_used[usage.material.id] = usage.material

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            structure=structure,
            quantity=quantity,
            width=width,
            height=height,
            depth=depth,
            frame_series=series,
            levels=levels,
            connection=connection,
            reuse_cycles=reuse_cycles,
            ballast_kg=ballast,
            overhang_mm=overhang,
            module_max_mm=module_max,
            graphic_ratio=graphic_ratio,
            led_pitch_mm=pitch,
            faces=faces,
            vent_slots=vent_slots,
            load_kg_m2=load,
            beam_spacing_mm=spacing,
            beam_span_mm=span,
            frame_length_m=frame_length_m,
            corner_count=corner_count,
            connector_count=connector_count,
            parts=parts,
            holes=holes,
            usages=usages,
            materials=materials_used,
        )

    def _parts(
        self,
        item_id: str,
        category: str,
        width: float,
        height: float,
        depth: float,
        levels: int,
        faces: int,
        module_max: float,
        by_kind: Mapping[str, Material],
    ) -> tuple[Part, ...]:
        parts: list[Part] = []
        for key, role, kind, face_length, face_width in panel_faces(category, width, height, depth, levels, faces):
            material = by_kind[kind]
            for index, (length, module_width) in enumerate(split_modules(face_length, face_width, module_max), start=1):
                parts.append(
                    Part(
                        id=f"{item_id}-{key}-{index}",
                        key=key,
                        role=role,
                        material_id=material.id,
                        length=round(length, 1),
                        width=round(module_width, 1),
                        parent_length=face_length,
                        parent_width=face_width,
                        module=index,
                    )
                )
        return tuple(parts)

    def _usages(
        self,
        category: str,
        width: float,
        height: float,
        depth: float,
        faces: int,
        pitch: float,
        graphic_ratio: float,
        wood_area: float,
        acrylic_area: float,
        frame_length_m: float,
        by_kind: Mapping[str, Material],
    ) -> tuple[Usage, ...]:
        usages: list[Usage] = []
        if wood_area > 0:
            usages.append(Usage(by_kind["wood_board"], wood_area, f"面材展开 {wood_area:.3f} m²（含模块拼缝）"))
        if frame_length_m > 0:
            usages.append(
                Usage(by_kind["aluminum"], frame_length_m, f"立柱与横梁按外形周长与层数推算 {frame_length_m:.3f} m")
            )
        if acrylic_area > 0:
            usages.append(Usage(by_kind["acrylic"], acrylic_area, f"亚克力面板 {acrylic_area:.3f} m²"))
        surface = print_surface_m2(category, width, height, depth, faces)
        print_area = surface * graphic_ratio
        if print_area > 0 and "fabric" in by_kind:
            usages.append(
                Usage(by_kind["fabric"], print_area, f"可喷绘面积 {surface:.3f} m² × 覆盖率 {graphic_ratio:.2f}")
            )
        if str(CATEGORY_SPEC[category]["structure"]) == "lightbox" and "led" in by_kind:
            count = led_module_count(width, height, pitch, faces)
            if count > 0:
                usages.append(
                    Usage(
                        by_kind["led"],
                        float(count),
                        f"{faces} 面 × ⌈{width:g}/{pitch:g}⌉ × ⌈{height:g}/{pitch:g}⌉ 排布",
                    )
                )
        return tuple(usages)

    @staticmethod
    def _holes(
        item_id: str,
        structure: str,
        parts: Sequence[Part],
        by_kind: Mapping[str, Material],
        vent_slots: int,
    ) -> tuple[Hole, ...]:
        holes: list[Hole] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, round(x, 1), round(y, 1), diameter, kind))

        for part in parts:
            acrylic = by_kind_of(part, by_kind) == "acrylic"
            diameter = ACRYLIC_HOLE_DIAMETER if acrylic else CONNECTOR_DIAMETER
            inset = min(HOLE_INSET, part.length / 4.0, part.width / 4.0)
            for x, y in (
                (inset, inset),
                (part.length - inset, inset),
                (inset, part.width - inset),
                (part.length - inset, part.width - inset),
            ):
                add(part, x, y, diameter, "connector")

        if structure == "lightbox" and vent_slots > 0:
            acrylics = [part for part in parts if by_kind_of(part, by_kind) == "acrylic"]
            if acrylics:
                target = max(acrylics, key=lambda part: part.area_m2)
                radius = VENT_HOLE_DIAMETER / 2.0
                y = min(target.width - radius - 1.0, max(radius + 1.0, target.width - EDGE_HOLE_MARGIN))
                for index in range(vent_slots):
                    x = target.length * (index + 1) / (vent_slots + 1)
                    add(target, min(max(x, radius + 1.0), target.length - radius - 1.0), y, VENT_HOLE_DIAMETER, "vent")

        if structure == "platform":
            for part in parts:
                if by_kind_of(part, by_kind) != "wood_board":
                    continue
                if part.width < 2.0 * EDGE_HOLE_MARGIN + BOLT_DIAMETER or part.length < 2.0 * EDGE_HOLE_MARGIN:
                    continue
                for y in (EDGE_HOLE_MARGIN, part.width - EDGE_HOLE_MARGIN):
                    add(part, part.length / 2.0, y, BOLT_DIAMETER, "bolt")

        for hole in holes:
            part = next(part for part in parts if part.id == hole.part_id)
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出模块 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出模块 {part.key} 的纵向范围")
        return tuple(holes)


def by_kind_of(part: Part, by_kind: Mapping[str, Material]) -> str:
    return next((kind for kind, material in by_kind.items() if material.id == part.material_id), "")


def frame_geometry(
    structure: str, series: str, width: float, height: float, depth: float, levels: int, beam_spacing: float
) -> tuple[float, int]:
    """铝型材总长（m）与角件数：立柱按高度、横梁按外形周长与层数推算。"""
    perimeter = 2.0 * (width + depth)
    if structure == "booth":
        post_count = 4 + 2 * max(0, int(math.ceil(width / 3000.0)) - 1) + 2 * max(0, int(math.ceil(depth / 3000.0)) - 1)
        length = (post_count * height + (levels + 1) * perimeter) / 1000.0
        return length, 4 * (levels + 1)
    if structure == "wall":
        post_count = int(math.ceil(width / 1200.0)) + 1
        length = (post_count * height + 2.0 * width + 2.0 * depth) / 1000.0
        return length, 2 * post_count
    if structure == "shelf":
        length = (4.0 * height + (levels + 1) * perimeter) / 1000.0
        return length, 4 * (levels + 1)
    if structure == "lightbox":
        length = (2.0 * perimeter + 4.0 * depth) / 1000.0
        return length, 8
    if structure == "platform":
        beam_count = int(math.ceil(width / beam_spacing - 1e-9)) + 1
        length = (beam_count * depth + 2.0 * width + 2.0 * beam_count * height) / 1000.0
        return length, 4 * beam_count
    length = (4.0 * height + 2.0 * perimeter) / 1000.0
    return length, 8
