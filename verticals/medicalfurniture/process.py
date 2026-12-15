"""医疗家具工艺引擎：设计 → 多材料下料部件、池体开孔、五金孔位与铝型材支架。

柜体按结构展开：柜类拆成顶/底板、侧板、背板、层板、门板、抽屉面板、踢脚板与台面；
护士站拆成低位工作台面、高位台面、挡水、前/背板与侧板；检验台拆成台面、挡水与柜体；
洗手池柜在台面上开池体孔与龙头孔，并加上不锈钢池体；候诊台拆成座椅板、靠背板与铝型材支架。
所有尺寸、孔位、面积与承载都只算一次，后续阶段只读这份数据。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import (
    CATEGORY_SPEC,
    COUNTER_DEPTH,
    DEFAULT_PLINTH,
    DRAWER_FACE_HEIGHT,
    FAUCET_GAP,
    HANDLE_DIAMETER,
    HANDLE_INSET,
    HANDLE_PITCH,
    HINGE_CUP_DIAMETER,
    HINGE_CUP_X,
    MOUNT_HOLE_DIAMETER,
    MOUNT_HOLE_INSET,
    SEAT_GAP,
    SHELF_SETBACK,
    SYSTEM_HOLE_DIAMETER,
    SYSTEM_HOLE_INSET,
    SYSTEM_HOLE_STEP,
    DesignError,
    Hole,
    Item,
    Material,
    Opening,
    Part,
    hinge_hole_positions,
    load_materials,
    utility_hole_positions,
    vent_hole_positions,
)

ALL_SIDES = ("top", "bottom", "left", "right")
HEIGHT_TOLERANCE = 0.5


class MedicalFurnitureProcessEngine:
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

    # ---- 单件 -----------------------------------------------------------
    def _item(self, raw: Mapping[str, Any], materials: dict[str, Material]) -> Item:
        item_id = str(raw["id"])
        category = str(raw["category"])
        if category not in CATEGORY_SPEC:
            raise DesignError(f"单件 {item_id} 的品类未知：{category}")
        spec = CATEGORY_SPEC[category]
        structure = str(spec["structure"])

        quantity = int(raw["quantity"])
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")

        width = float(raw["width_mm"])
        depth = float(raw["depth_mm"])
        height = float(raw["height_mm"])
        if min(width, depth, height) <= 0:
            raise DesignError(f"单件 {item_id} 的宽高深必须为正")

        body = self._material(raw.get("body_material"), materials, item_id, "柜体", ("antibacterial", "ss304"))
        if body is None:
            raise DesignError(f"单件 {item_id} 缺少柜体材料")
        worktop = self._material(raw.get("worktop_material"), materials, item_id, "台面", ("solid_surface", "ss304"))
        if spec.get("worktop") and worktop is None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 需要台面材料")
        if not spec.get("worktop") and worktop is not None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不带独立台面")
        basin = self._material(raw.get("basin_material"), materials, item_id, "池体", ("ss304",))
        if spec.get("basin") and basin is None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 需要不锈钢池体材料")
        if not spec.get("basin") and basin is not None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不带池体")
        frame = self._material(raw.get("frame_material"), materials, item_id, "铝型材", ("aluminum",))
        if spec.get("frame") and frame is None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 需要铝型材支架")

        door_count = int(raw.get("door_count", 0))
        drawer_count = int(raw.get("drawer_count", 0))
        shelf_count = int(raw.get("shelf_count", 0))
        seat_count = int(raw.get("seat_count", 0))
        for label, value, key in (
            ("门", door_count, "doors"),
            ("抽屉", drawer_count, "drawers"),
            ("层板", shelf_count, "shelves"),
            ("座椅", seat_count, "seats"),
        ):
            low, high = spec[key]
            if not low <= value <= high:
                raise DesignError(f"单件 {item_id} 的{label}数量 {value} 不在品类窗口 {low}–{high} 内")

        door_gap = float(raw.get("door_gap_mm", 2.0))
        drawer_gap = float(raw.get("drawer_gap_mm", 2.0))
        if door_count > 0 and door_gap <= 0:
            raise DesignError(f"单件 {item_id} 的门缝必须为正")
        if drawer_count > 0 and drawer_gap <= 0:
            raise DesignError(f"单件 {item_id} 的抽屉面缝必须为正")

        if door_count > 0 and raw.get("hinges_per_door") is None:
            raise DesignError(f"单件 {item_id} 有门板时必须给出每扇门的铰链数")
        hinges_per_door = int(raw.get("hinges_per_door", 0))
        if hinges_per_door < 0:
            raise DesignError(f"单件 {item_id} 的铰链数不能为负")

        corner_radius = float(raw["corner_radius_mm"])
        if corner_radius < 0:
            raise DesignError(f"单件 {item_id} 的圆角半径不能为负")

        plinth = float(raw.get("plinth_height_mm", DEFAULT_PLINTH))
        counter_height = float(raw.get("counter_height_mm", 0.0))
        worktop_height = float(raw.get("worktop_height_mm", 0.0))
        seat_height = float(raw.get("seat_height_mm", 0.0))
        backsplash = float(raw.get("backsplash_height_mm", 0.0))
        back_height = float(raw.get("back_height_mm", 0.0))
        if plinth < 0:
            raise DesignError(f"单件 {item_id} 的踢脚高度不能为负")
        if structure == "station":
            if min(counter_height, worktop_height, backsplash) <= 0:
                raise DesignError(f"单件 {item_id} 的护士站需要台面高度、工作台高度与挡水高度")
            if counter_height <= worktop_height:
                raise DesignError(f"单件 {item_id} 的高位台面必须高于低位工作台")
            derived = counter_height + backsplash
        elif structure in ("bench", "sink_cabinet"):
            if min(worktop_height, backsplash) <= 0:
                raise DesignError(f"单件 {item_id} 需要台面高度与挡水高度")
            derived = worktop_height + backsplash
        elif structure == "seat_bench":
            if min(seat_height, back_height) <= 0:
                raise DesignError(f"单件 {item_id} 的候诊台需要座高与靠背高度")
            derived = seat_height + back_height
        else:
            derived = height
        if abs(derived - height) > HEIGHT_TOLERANCE:
            raise DesignError(
                f"单件 {item_id} 的总高 {height:g} mm 与台面/座椅高度推算值 {derived:g} mm 不一致"
            )

        utility = raw.get("utility_holes") or {}
        utility_count = int(utility.get("count", 0))
        utility_diameter = float(utility.get("diameter_mm", 0.0))
        utility_margin = float(utility.get("edge_margin_mm", 0.0))
        utility_spacing = float(utility.get("spacing_mm", 0.0))
        if utility_count < 0:
            raise DesignError(f"单件 {item_id} 的水电孔数量不能为负")
        if utility_count > 0:
            if worktop is None:
                raise DesignError(f"单件 {item_id} 没有台面，不能开水电孔")
            if utility_diameter <= 0 or utility_margin < 0 or utility_spacing <= 0:
                raise DesignError(f"单件 {item_id} 的水电孔孔径、边距与间距必须为正")
        if structure in ("station", "bench") and utility_count < 1:
            raise DesignError(f"单件 {item_id} 的护士站/检验台必须开走线孔")

        sink = raw.get("sink") or {}
        if spec.get("basin"):
            sink_cutout_width = float(sink.get("cutout_width_mm", 0.0))
            sink_cutout_depth = float(sink.get("cutout_depth_mm", 0.0))
            sink_bowl_depth = float(sink.get("bowl_depth_mm", 0.0))
            sink_margin = float(sink.get("edge_margin_mm", 0.0))
            faucet_diameter = float(sink.get("faucet_hole_diameter_mm", 0.0))
            if min(sink_cutout_width, sink_cutout_depth, sink_bowl_depth, sink_margin, faucet_diameter) <= 0:
                raise DesignError(f"单件 {item_id} 的洗手池开孔、池深、边距与龙头孔径必须为正")
        else:
            if sink:
                raise DesignError(f"单件 {item_id} 的品类 {category} 不带洗手池")
            sink_cutout_width = sink_cutout_depth = sink_bowl_depth = sink_margin = faucet_diameter = 0.0

        vent = raw.get("vent_holes") or {}
        vent_count = int(vent.get("count", 0))
        vent_diameter = float(vent.get("diameter_mm", 0.0))
        if spec.get("vent"):
            if vent_count < 1 or vent_diameter <= 0:
                raise DesignError(f"单件 {item_id} 的被服柜必须给出通风百叶孔数量与孔径")
            if door_count < 1:
                raise DesignError(f"单件 {item_id} 的通风百叶孔开在门板上，必须有门")
        elif vent_count > 0:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不开通风百叶孔")

        load = raw.get("load") or {}
        shelf_load = float(load.get("shelf_load_kg", 0.0))
        cabinet_load = float(load.get("cabinet_load_kg", 0.0))
        worktop_load = float(load.get("worktop_load_kg_m2", 0.0))
        if min(shelf_load, cabinet_load, worktop_load) < 0:
            raise DesignError(f"单件 {item_id} 的承载声明不能为负")

        if structure == "cabinet":
            parts = self._cabinet_parts(
                item_id, body, worktop, width, depth, height, plinth, shelf_count, door_count, drawer_count, door_gap, drawer_gap
            )
        elif structure == "station":
            parts = self._station_parts(item_id, body, worktop, width, depth, plinth, counter_height, worktop_height, backsplash)
        elif structure == "bench":
            parts = self._bench_parts(item_id, body, worktop, width, depth, worktop_height, backsplash, plinth, shelf_count)
        elif structure == "sink_cabinet":
            parts = self._cabinet_parts(
                item_id, body, worktop, width, depth, height, plinth, shelf_count, door_count, drawer_count, door_gap, drawer_gap
            )
            parts.append(
                Part(
                    f"{item_id}-basin",
                    "basin_bowl",
                    "不锈钢池体",
                    basin.id,
                    basin.kind,
                    sink_cutout_width + 2.0 * sink_bowl_depth,
                    sink_cutout_depth + 2.0 * sink_bowl_depth,
                    1,
                    (),
                    ALL_SIDES,
                    ALL_SIDES,
                )
            )
        else:
            parts = self._seat_parts(item_id, body, width, depth, seat_count, back_height)

        holes, openings = self._holes(
            item_id=item_id,
            parts=parts,
            door_count=door_count,
            hinges_per_door=hinges_per_door,
            shelf_count=shelf_count,
            utility_count=utility_count,
            utility_diameter=utility_diameter,
            utility_margin=utility_margin,
            utility_spacing=utility_spacing,
            sink_cutout_width=sink_cutout_width,
            sink_cutout_depth=sink_cutout_depth,
            sink_margin=sink_margin,
            faucet_diameter=faucet_diameter,
            vent_count=vent_count,
            vent_diameter=vent_diameter,
        )

        if frame is None:
            frame_length = 0.0
        elif structure == "seat_bench":
            supports = seat_count + 1
            frame_length = (
                2.0 * supports * seat_height
                + 2.0 * width
                + supports * depth
                + 2.0 * supports * (seat_height + back_height)
            )
        elif structure == "station":
            frame_length = 2.0 * (width + depth)
        else:
            frame_length = width

        used: list[Material] = [body]
        for extra in (worktop, basin, frame):
            if extra is not None and extra.id not in {row.id for row in used}:
                used.append(extra)

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            structure=structure,
            quantity=quantity,
            width=width,
            depth=depth,
            height=height,
            body=body,
            worktop=worktop,
            basin=basin,
            frame=frame,
            materials=tuple(used),
            parts=tuple(parts),
            holes=holes,
            openings=openings,
            shelf_count=shelf_count,
            door_count=door_count,
            drawer_count=drawer_count,
            seat_count=seat_count,
            plinth_height=plinth,
            counter_height=counter_height,
            worktop_height=worktop_height,
            seat_height=seat_height,
            backsplash_height=backsplash,
            door_gap=door_gap,
            drawer_gap=drawer_gap,
            hinges_per_door=hinges_per_door,
            corner_radius=corner_radius,
            foot_pedal=bool(raw.get("foot_pedal", False)),
            sealed=bool(raw.get("sealed", False)),
            utility_hole_count=utility_count,
            utility_hole_diameter=utility_diameter,
            utility_hole_edge_margin=utility_margin,
            utility_hole_spacing=utility_spacing,
            sink_cutout_width=sink_cutout_width,
            sink_cutout_depth=sink_cutout_depth,
            sink_edge_margin=sink_margin,
            sink_bowl_depth=sink_bowl_depth,
            faucet_hole_diameter=faucet_diameter,
            vent_hole_count=vent_count,
            vent_hole_diameter=vent_diameter,
            shelf_load_kg=shelf_load,
            cabinet_load_kg=cabinet_load,
            worktop_load_kg_m2=worktop_load,
            frame_length_mm=frame_length,
        )

    @staticmethod
    def _material(
        material_id: Any,
        materials: Mapping[str, Material],
        item_id: str,
        label: str,
        kinds: Sequence[str],
    ) -> Material | None:
        if material_id is None:
            return None
        material = materials.get(str(material_id))
        if material is None:
            raise DesignError(f"单件 {item_id} 引用了不存在的{label}材料 {material_id}")
        if material.kind not in kinds:
            raise DesignError(f"单件 {item_id} 的{label}材料 {material.id} 的类型应为 {'/'.join(kinds)}")
        return material

    # ---- 部件 -----------------------------------------------------------
    @staticmethod
    def _worktop_part(item_id: str, worktop: Material, length: float, width: float, key: str, role: str) -> Part:
        sheet = worktop.kind == "ss304"
        return Part(
            f"{item_id}-{key}",
            key,
            role,
            worktop.id,
            worktop.kind,
            length,
            width,
            1,
            (),
            ("top", "bottom") if sheet else (),
            (),
            True,
        )

    @staticmethod
    def _backsplash_part(item_id: str, worktop: Material, length: float, height: float) -> Part:
        sheet = worktop.kind == "ss304"
        return Part(
            f"{item_id}-backsplash",
            "backsplash",
            "挡水",
            worktop.id,
            worktop.kind,
            length,
            height,
            1,
            (),
            ("bottom",) if sheet else (),
            (),
        )

    @staticmethod
    def _carcass(
        item_id: str,
        body: Material,
        inner_width: float,
        carcass_depth: float,
        body_height: float,
        plinth: float,
        shelf_count: int,
    ) -> list[Part]:
        sheet = body.kind == "ss304"

        def part(
            suffix: str,
            key: str,
            role: str,
            length: float,
            width: float,
            quantity: int = 1,
            board_sides: tuple[str, ...] = (),
            bend: tuple[str, ...] = (),
            weld: tuple[str, ...] = (),
        ) -> Part:
            if sheet:
                return Part(f"{item_id}-{suffix}", key, role, body.id, body.kind, length, width, quantity, (), bend, weld)
            return Part(f"{item_id}-{suffix}", key, role, body.id, body.kind, length, width, quantity, board_sides)

        parts = [
            part("top", "top_plate", "顶板", inner_width, carcass_depth, 1, ("bottom",), ("top", "bottom"), ("left", "right")),
            part("bottom", "bottom_plate", "底板", inner_width, carcass_depth, 1, ("bottom",), ("top", "bottom"), ("left", "right")),
            part("side", "side_panel", "侧板", carcass_depth, body_height, 2, ("left",), ("left", "right"), ("top", "bottom")),
            part("back", "back_panel", "背板", inner_width, body_height, 1, (), ("top", "bottom"), ("left", "right")),
        ]
        if shelf_count > 0:
            parts.append(
                part(
                    "shelf",
                    "shelf",
                    "层板",
                    inner_width,
                    carcass_depth - SHELF_SETBACK,
                    shelf_count,
                    ("bottom",),
                    ("bottom", "left", "right"),
                )
            )
        if plinth > 0:
            parts.append(part("plinth", "plinth_board", "踢脚板", inner_width, plinth, 1, (), ("top",)))
        return parts

    def _cabinet_parts(
        self,
        item_id: str,
        body: Material,
        worktop: Material | None,
        width: float,
        depth: float,
        height: float,
        plinth: float,
        shelf_count: int,
        door_count: int,
        drawer_count: int,
        door_gap: float,
        drawer_gap: float,
    ) -> list[Part]:
        thickness = body.thickness
        top_thickness = worktop.thickness if worktop is not None else 0.0
        body_height = height - plinth - top_thickness
        carcass_depth = depth - thickness
        inner_width = width - 2.0 * thickness
        if min(body_height, carcass_depth, inner_width) <= 0:
            raise DesignError(f"柜体 {item_id} 的内部尺寸不为正")
        parts = self._carcass(item_id, body, inner_width, carcass_depth, body_height, plinth, shelf_count)
        sheet = body.kind == "ss304"
        if door_count > 0:
            door_zone = body_height - drawer_count * (DRAWER_FACE_HEIGHT + drawer_gap)
            door_height = door_zone - 2.0 * door_gap
            door_width = (width - (door_count + 1) * door_gap) / door_count
            if min(door_height, door_width) <= 0:
                raise DesignError(f"柜体 {item_id} 的门板尺寸不为正")
            parts.append(
                Part(
                    f"{item_id}-door",
                    "door",
                    "门板",
                    body.id,
                    body.kind,
                    door_width,
                    door_height,
                    door_count,
                    () if sheet else ALL_SIDES,
                    ALL_SIDES if sheet else (),
                    (),
                    True,
                )
            )
        if drawer_count > 0:
            face_width = width - 2.0 * drawer_gap
            if face_width <= 0:
                raise DesignError(f"柜体 {item_id} 的抽屉面板尺寸不为正")
            parts.append(
                Part(
                    f"{item_id}-drawer",
                    "drawer_front",
                    "抽屉面板",
                    body.id,
                    body.kind,
                    face_width,
                    DRAWER_FACE_HEIGHT,
                    drawer_count,
                    () if sheet else ALL_SIDES,
                    ALL_SIDES if sheet else (),
                    (),
                    True,
                )
            )
        if worktop is not None:
            parts.append(self._worktop_part(item_id, worktop, width, depth, "worktop", "台面"))
        return parts

    def _station_parts(
        self,
        item_id: str,
        body: Material,
        worktop: Material,
        width: float,
        depth: float,
        plinth: float,
        counter_height: float,
        worktop_height: float,
        backsplash: float,
    ) -> list[Part]:
        thickness = body.thickness
        top_thickness = worktop.thickness
        front_height = counter_height - top_thickness - plinth
        back_height = worktop_height - top_thickness - plinth
        inner_width = width - 2.0 * thickness
        lower_depth = depth - COUNTER_DEPTH
        if min(front_height, back_height, inner_width, lower_depth) <= 0:
            raise DesignError(f"护士站 {item_id} 的台体尺寸不为正")
        sheet = body.kind == "ss304"
        parts = [
            self._worktop_part(item_id, worktop, width, lower_depth, "worktop", "低位工作台面"),
            self._worktop_part(item_id, worktop, width, COUNTER_DEPTH, "counter", "高位台面"),
            self._backsplash_part(item_id, worktop, width, backsplash),
            Part(
                f"{item_id}-front",
                "front_panel",
                "前面板",
                body.id,
                body.kind,
                inner_width,
                front_height,
                1,
                () if sheet else ALL_SIDES,
                ALL_SIDES if sheet else (),
                (),
                True,
            ),
            Part(
                f"{item_id}-side",
                "side_panel",
                "侧板",
                body.id,
                body.kind,
                depth,
                front_height,
                2,
                () if sheet else ("left",),
                ALL_SIDES if sheet else (),
                ("top", "bottom") if sheet else (),
            ),
            Part(
                f"{item_id}-back",
                "back_panel",
                "背板",
                body.id,
                body.kind,
                inner_width,
                back_height,
                1,
                (),
                ("top", "bottom") if sheet else (),
                ("left", "right") if sheet else (),
            ),
        ]
        if plinth > 0:
            parts.append(
                Part(
                    f"{item_id}-plinth",
                    "plinth_board",
                    "踢脚板",
                    body.id,
                    body.kind,
                    inner_width,
                    plinth,
                    1,
                    (),
                    ("top",) if sheet else (),
                )
            )
        return parts

    def _bench_parts(
        self,
        item_id: str,
        body: Material,
        worktop: Material,
        width: float,
        depth: float,
        worktop_height: float,
        backsplash: float,
        plinth: float,
        shelf_count: int,
    ) -> list[Part]:
        thickness = body.thickness
        body_height = worktop_height - worktop.thickness - plinth
        carcass_depth = depth - thickness
        inner_width = width - 2.0 * thickness
        if min(body_height, carcass_depth, inner_width) <= 0:
            raise DesignError(f"检验台 {item_id} 的柜体尺寸不为正")
        parts = [
            self._worktop_part(item_id, worktop, width, depth, "worktop", "台面"),
            self._backsplash_part(item_id, worktop, width, backsplash),
        ]
        parts.extend(self._carcass(item_id, body, inner_width, carcass_depth, body_height, plinth, shelf_count))
        return parts

    @staticmethod
    def _seat_parts(item_id: str, body: Material, width: float, depth: float, seat_count: int, back_height: float) -> list[Part]:
        seat_width = (width - (seat_count + 1) * SEAT_GAP) / seat_count
        if seat_width <= 0:
            raise DesignError(f"候诊台 {item_id} 的座椅板尺寸不为正")
        sheet = body.kind == "ss304"
        return [
            Part(
                f"{item_id}-seat",
                "seat_board",
                "座椅板",
                body.id,
                body.kind,
                seat_width,
                depth,
                seat_count,
                () if sheet else ALL_SIDES,
                ALL_SIDES if sheet else (),
                (),
                True,
            ),
            Part(
                f"{item_id}-back",
                "back_board",
                "靠背板",
                body.id,
                body.kind,
                seat_width,
                back_height,
                seat_count,
                () if sheet else ALL_SIDES,
                ALL_SIDES if sheet else (),
                (),
                True,
            ),
        ]

    # ---- 开孔 -----------------------------------------------------------
    def _holes(
        self,
        *,
        item_id: str,
        parts: Sequence[Part],
        door_count: int,
        hinges_per_door: int,
        shelf_count: int,
        utility_count: int,
        utility_diameter: float,
        utility_margin: float,
        utility_spacing: float,
        sink_cutout_width: float,
        sink_cutout_depth: float,
        sink_margin: float,
        faucet_diameter: float,
        vent_count: int,
        vent_diameter: float,
    ) -> tuple[tuple[Hole, ...], tuple[Opening, ...]]:
        by_key = {part.key: part for part in parts}
        holes: list[Hole] = []
        openings: list[Opening] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        worktop = by_key.get("worktop")
        if worktop is not None and utility_count > 0:
            for x, y in utility_hole_positions(
                utility_count, utility_diameter, utility_margin, utility_spacing, worktop.length, worktop.width
            ):
                add(worktop, x, y, utility_diameter, "utility")

        if worktop is not None and sink_cutout_width > 0:
            openings.append(
                Opening(
                    "O1",
                    worktop.id,
                    (worktop.length - sink_cutout_width) / 2.0,
                    sink_margin,
                    sink_cutout_width,
                    sink_cutout_depth,
                    "basin",
                )
            )
            radius = faucet_diameter / 2.0
            add(
                worktop,
                worktop.length / 2.0,
                sink_margin + sink_cutout_depth + FAUCET_GAP + radius,
                faucet_diameter,
                "faucet",
            )

        door = by_key.get("door")
        if door is not None:
            for y in hinge_hole_positions(door.width, hinges_per_door):
                add(door, HINGE_CUP_X, y, HINGE_CUP_DIAMETER, "hinge")
            if door_count > 0:
                add(door, door.length - HANDLE_INSET, door.width / 2.0, HANDLE_DIAMETER, "handle")
            if vent_count > 0:
                columns = max(1, -(-vent_count // 2))
                if door.length / columns < 1.5 * vent_diameter:
                    raise DesignError(f"单件 {item_id} 的门板排不下 {vent_count} 个通风百叶孔")
                for x, y in vent_hole_positions(vent_count, vent_diameter, door.length, door.width):
                    add(door, x, y, vent_diameter, "vent")

        drawer = by_key.get("drawer_front")
        if drawer is not None:
            center = drawer.length / 2.0
            for x in (center - HANDLE_PITCH / 2.0, center + HANDLE_PITCH / 2.0):
                add(drawer, x, drawer.width / 2.0, HANDLE_DIAMETER, "handle")

        side = by_key.get("side_panel")
        if side is not None and shelf_count > 0:
            for index in range(1, shelf_count + 1):
                y = side.width * index / (shelf_count + 1)
                for x in (SYSTEM_HOLE_INSET, side.length - SYSTEM_HOLE_INSET):
                    for offset in (-SYSTEM_HOLE_STEP, 0.0, SYSTEM_HOLE_STEP):
                        add(side, x, y + offset, SYSTEM_HOLE_DIAMETER, "system")

        seat = by_key.get("seat_board")
        if seat is not None:
            for x in (MOUNT_HOLE_INSET, seat.length - MOUNT_HOLE_INSET):
                for y in (MOUNT_HOLE_INSET, seat.width - MOUNT_HOLE_INSET):
                    add(seat, x, y, MOUNT_HOLE_DIAMETER, "mount")

        back = by_key.get("back_board")
        if back is not None:
            for x in (MOUNT_HOLE_INSET, back.length - MOUNT_HOLE_INSET):
                add(back, x, back.width / 2.0, MOUNT_HOLE_DIAMETER, "mount")

        by_id = {part.id: part for part in parts}
        for hole in holes:
            part = by_id.get(hole.part_id)
            if part is None:  # pragma: no cover - 孔只会加在已存在的部件上
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 引用了不存在的部件")
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的纵向范围")
        for opening in openings:
            part = by_id[opening.part_id]
            if opening.x < -1e-9 or opening.y < -1e-9:
                raise DesignError(f"单件 {item_id} 的开孔 {opening.id} 超出部件 {part.key}")
            if opening.x + opening.width > part.length + 1e-9 or opening.y + opening.height > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的开孔 {opening.id} 超出部件 {part.key}")
        return tuple(holes), tuple(openings)
