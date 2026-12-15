"""养老家具工艺引擎：设计 → 柜体/餐桌的下料部件、开孔、台面开孔与五金数量。

柜体类拆成侧板 + 顶底板 + 背板 + 层板 + 门板 + 抽屉面板 + 踢脚（或支脚）+ 台面 + 挡水，
餐桌拆成台面 + 四条桌腿 + 前后左右横撑；扶手柜在台面上立铝合金立柱托起扶手杆，浴室柜与
助浴柜用墙面支座装扶手杆。拉手孔、铰链孔开在门板与抽屉面板上，排水孔与台盆口开在台面上，
护理台在台面上开走线孔。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import (
    ALL_SIDES,
    BASIN_DEPTH_RATIO,
    BASIN_LENGTH_RATIO,
    CABLE_HOLE_MARGIN,
    CATEGORY_SPEC,
    DRAWER_FACE_HEIGHT,
    HANDLE_EDGE_OFFSET,
    HANDLE_HOLE_DIAMETER,
    HANDLE_HOLE_INSET,
    HANDLE_TYPES,
    HANDRAIL_TUBES,
    HINGE_HOLE_DIAMETER,
    HINGE_HOLE_INSET,
    HINGE_HOLE_X,
    KICK_PROFILE_WIDTH,
    LEG_WIDTH,
    PLINTH_HEIGHT,
    SHELF_SETBACK,
    TOP_OVERHANG,
    DesignError,
    Handrail,
    Hole,
    Item,
    Material,
    Opening,
    Part,
    kick_mass_per_m,
    load_materials,
    tube_mass_per_m,
)


class SeniorFurnitureProcessEngine:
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

        material = self._material(raw["material"], materials, item_id, "柜体主材")
        if not material.is_board:
            raise DesignError(f"单件 {item_id} 的柜体主材 {material.id} 必须是板材")

        quantity = int(raw["quantity"])
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")

        width = float(raw["width_mm"])
        depth = float(raw["depth_mm"])
        height = float(raw["height_mm"])
        if min(width, depth, height) <= 0:
            raise DesignError(f"单件 {item_id} 的宽高深必须为正")

        top_material = self._top_material(raw, materials, item_id, spec)
        top_thickness = top_material.thickness if top_material is not None else 0.0

        floor_clearance = float(raw.get("floor_clearance_mm", 0.0))
        plinth_recess = float(raw.get("plinth_recess_mm", 0.0))
        if floor_clearance < 0 or plinth_recess < 0:
            raise DesignError(f"单件 {item_id} 的离地高度与踢脚内缩不能为负")
        if floor_clearance > 0 and plinth_recess > 0:
            raise DesignError(f"单件 {item_id} 不能同时声明离地高度与踢脚内缩")

        shelf_count = int(raw.get("shelf_count", 0))
        door_count = int(raw.get("door_count", 0))
        drawer_count = int(raw.get("drawer_count", 0))
        if min(shelf_count, door_count, drawer_count) < 0:
            raise DesignError(f"单件 {item_id} 的层板、门与抽屉数量不能为负")
        if structure == "table" and (shelf_count or door_count or drawer_count):
            raise DesignError(f"餐桌 {item_id} 不带层板、门与抽屉")

        corner_radius = float(raw.get("corner_radius_mm", 0.0))
        top_front_radius = float(raw.get("top_front_radius_mm", 0.0))
        if corner_radius < 0 or top_front_radius < 0:
            raise DesignError(f"单件 {item_id} 的圆角半径不能为负")

        door_gap = float(raw.get("door_gap_mm", 0.0))
        drawer_gap = float(raw.get("drawer_gap_mm", 0.0))
        if door_count > 0 and door_gap <= 0:
            raise DesignError(f"单件 {item_id} 有门板时必须给出正的 door_gap_mm")
        if drawer_count > 0 and drawer_gap <= 0:
            raise DesignError(f"单件 {item_id} 有抽屉时必须给出正的 drawer_gap_mm")

        handle_type = str(raw.get("handle_type", "none"))
        if handle_type not in HANDLE_TYPES:
            raise DesignError(f"单件 {item_id} 的拉手形式未知：{handle_type}")
        handle_length = float(raw.get("handle_length_mm", 0.0))
        opening_force = float(raw.get("opening_force_n", 0.0))
        hinge_count = int(raw.get("hinge_count", 0))
        if door_count + drawer_count > 0:
            if handle_type == "none":
                raise DesignError(f"单件 {item_id} 有门或抽屉时必须声明拉手形式")
            if handle_length <= 0:
                raise DesignError(f"单件 {item_id} 的拉手长度必须为正")
            if opening_force < 0:
                raise DesignError(f"单件 {item_id} 的开门力不能为负")
        if door_count > 0 and hinge_count < 1:
            raise DesignError(f"单件 {item_id} 有门板时铰链数至少为 1")

        shelf_load = float(raw.get("shelf_load_kg", 0.0))
        if shelf_load < 0:
            raise DesignError(f"单件 {item_id} 的标称层载不能为负")
        top_joint_count = int(raw.get("top_joint_count", 0))
        if top_joint_count < 0:
            raise DesignError(f"单件 {item_id} 的台面接缝数不能为负")

        backsplash_height = float(raw.get("backsplash_height_mm", 0.0))
        drain_hole_diameter = float(raw.get("drain_hole_diameter_mm", 0.0))
        cable_hole_diameter = float(raw.get("cable_hole_diameter_mm", 0.0))
        if spec["wet"]:
            if top_material is None:
                raise DesignError(f"单件 {item_id} 涉水品类必须有台面")
            if backsplash_height <= 0:
                raise DesignError(f"单件 {item_id} 涉水品类必须给出正的挡水高度")
            if drain_hole_diameter <= 0:
                raise DesignError(f"单件 {item_id} 涉水品类必须给出正的排水孔孔径")
        if spec["cable"] and cable_hole_diameter <= 0:
            raise DesignError(f"单件 {item_id} 必须给出正的走线孔孔径")

        apron_height = float(raw.get("apron_height_mm", 0.0))
        leg_width = float(raw.get("leg_width_mm", 0.0))
        if structure == "table" and min(apron_height, leg_width) <= 0:
            raise DesignError(f"餐桌 {item_id} 必须给出正的横撑高度与桌腿宽度")

        handrail = self._handrail(raw, materials, item_id, spec, width, height)
        kick = self._kick_material(raw, materials, item_id, floor_clearance)

        if structure == "carcass":
            parts, geometry = self._carcass_parts(
                item_id=item_id,
                material=material,
                top_material=top_material,
                kick=kick,
                width=width,
                depth=depth,
                height=height,
                floor_clearance=floor_clearance,
                shelf_count=shelf_count,
                door_count=door_count,
                drawer_count=drawer_count,
                door_gap=door_gap,
                drawer_gap=drawer_gap,
                backsplash_height=backsplash_height,
                wet=bool(spec["wet"]),
                handrail=handrail,
            )
        else:
            parts, geometry = self._table_parts(
                item_id=item_id,
                material=material,
                top_material=top_material,
                width=width,
                depth=depth,
                height=height,
                apron_height=apron_height,
                leg_width=leg_width,
            )

        holes, openings = self._holes(
            item_id=item_id,
            parts=parts,
            handle_type=handle_type,
            handle_length=handle_length,
            hinge_count=hinge_count,
            drain_hole_diameter=drain_hole_diameter,
            cable_hole_diameter=cable_hole_diameter,
            wet=bool(spec["wet"]),
            cable=bool(spec["cable"]),
        )

        used: list[Material] = [material]
        for extra in (top_material, kick, materials.get(handrail.material_id) if handrail is not None else None):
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
            material=material,
            materials=tuple(used),
            parts=parts,
            holes=holes,
            openings=openings,
            floor_clearance=floor_clearance,
            plinth_recess=plinth_recess,
            base_height=geometry["base_height"],
            body_height=geometry["body_height"],
            inner_width=geometry["inner_width"],
            top_thickness=top_thickness,
            shelf_count=shelf_count,
            shelf_load_kg=shelf_load,
            door_count=door_count,
            door_width=geometry["door_width"],
            door_height=geometry["door_height"],
            door_gap=door_gap,
            hinge_count=hinge_count,
            drawer_count=drawer_count,
            drawer_gap=drawer_gap,
            corner_radius=corner_radius,
            top_front_radius=top_front_radius,
            handle_type=handle_type,
            handle_length=handle_length,
            opening_force=opening_force,
            top_joint_count=top_joint_count,
            backsplash_height=backsplash_height,
            drain_hole_diameter=drain_hole_diameter,
            cable_hole_diameter=cable_hole_diameter,
            apron_height=apron_height,
            leg_width=leg_width,
            handrail=handrail,
        )

    # ---- 材料 -----------------------------------------------------------
    @staticmethod
    def _material(material_id: Any, materials: Mapping[str, Material], item_id: str, label: str) -> Material:
        material = materials.get(str(material_id))
        if material is None:
            raise DesignError(f"单件 {item_id} 引用了不存在的{label} {material_id}")
        return material

    def _top_material(
        self, raw: Mapping[str, Any], materials: Mapping[str, Material], item_id: str, spec: Mapping[str, Any]
    ) -> Material | None:
        required = str(spec["top"])
        raw_id = raw.get("top_material")
        if raw_id is None:
            if required != "none":
                raise DesignError(f"单件 {item_id} 的品类需要台面材料 top_material")
            return None
        top = self._material(raw_id, materials, item_id, "台面材料")
        if top.kind == "aluminum":
            raise DesignError(f"单件 {item_id} 的台面材料 {top.id} 不能是型材")
        if required == "board" and not top.is_board:
            raise DesignError(f"单件 {item_id} 的台面必须是板材，收到 {top.kind}")
        if required == "stone" and top.kind != "solid_surface":
            raise DesignError(f"单件 {item_id} 的台面必须是人造石，收到 {top.kind}")
        return top

    def _kick_material(
        self, raw: Mapping[str, Any], materials: Mapping[str, Material], item_id: str, floor_clearance: float
    ) -> Material | None:
        raw_id = raw.get("kick_material")
        if raw_id is None:
            return None
        kick = self._material(raw_id, materials, item_id, "踢脚型材")
        if kick.kind != "aluminum":
            raise DesignError(f"单件 {item_id} 的踢脚型材 {kick.id} 必须是铝合金")
        if floor_clearance > 0:
            raise DesignError(f"单件 {item_id} 离地安装时不需要踢脚型材")
        return kick

    def _handrail(
        self,
        raw: Mapping[str, Any],
        materials: Mapping[str, Material],
        item_id: str,
        spec: Mapping[str, Any],
        width: float,
        height: float,
    ) -> Handrail | None:
        raw_rail = raw.get("handrail")
        if raw_rail is None:
            if spec["handrail"]:
                raise DesignError(f"单件 {item_id} 的品类必须配扶手")
            return None
        material = self._material(raw.get("handrail_material"), materials, item_id, "扶手型材")
        if material.kind != "aluminum":
            raise DesignError(f"单件 {item_id} 的扶手型材 {material.id} 必须是铝合金")
        diameter = float(raw_rail["diameter_mm"])
        wall = HANDRAIL_TUBES.get(diameter)
        if wall is None:
            raise DesignError(
                f"单件 {item_id} 的扶手外径 {diameter:g} mm 不在型材表内（{'、'.join(f'{value:g}' for value in HANDRAIL_TUBES)}）"
            )
        if abs(material.thickness - wall) > 1e-6:
            raise DesignError(f"单件 {item_id} 的扶手型材壁厚应为 {wall:g} mm，收到 {material.thickness:g} mm")
        support_count = int(raw_rail["support_count"])
        if support_count < 2:
            raise DesignError(f"单件 {item_id} 的扶手支座数至少为 2")
        rail_height = float(raw_rail["height_mm"])
        mounted = str(spec["rail_mount"])
        post_length = rail_height - height if mounted == "post" else 0.0
        if mounted == "post" and post_length <= 0:
            raise DesignError(f"单件 {item_id} 的扶手高度必须高于柜体高度")
        return Handrail(
            height=rail_height,
            diameter=diameter,
            wall=wall,
            wall_gap=float(raw_rail["wall_gap_mm"]),
            support_count=support_count,
            continuous=bool(raw_rail.get("continuous", True)),
            rated_load_kn=float(raw_rail["rated_load_kn"]),
            length=width,
            post_length=post_length,
            material_id=material.id,
            mounted=mounted,
        )

    # ---- 部件 -----------------------------------------------------------
    def _carcass_parts(
        self,
        *,
        item_id: str,
        material: Material,
        top_material: Material | None,
        kick: Material | None,
        width: float,
        depth: float,
        height: float,
        floor_clearance: float,
        shelf_count: int,
        door_count: int,
        drawer_count: int,
        door_gap: float,
        drawer_gap: float,
        backsplash_height: float,
        wet: bool,
        handrail: Handrail | None,
    ) -> tuple[tuple[Part, ...], dict[str, float]]:
        thickness = material.thickness
        top_thickness = top_material.thickness if top_material is not None else 0.0
        base = floor_clearance if floor_clearance > 0 else PLINTH_HEIGHT
        body = height - base - top_thickness
        inner_width = width - 2.0 * thickness
        drawer_block = drawer_count * (DRAWER_FACE_HEIGHT + drawer_gap)
        door_height = body - drawer_block if door_count > 0 else 0.0
        door_width = (width - (door_count - 1) * door_gap) / door_count if door_count > 0 else 0.0
        shelf_depth = depth - SHELF_SETBACK
        if min(body, inner_width, shelf_depth) <= 0:
            raise DesignError(f"柜体 {item_id} 的内部尺寸不为正")
        if door_count > 0 and min(door_width, door_height) <= 0:
            raise DesignError(f"柜体 {item_id} 的门板尺寸不为正")
        if drawer_count > 0 and width - 2.0 * drawer_gap <= 0:
            raise DesignError(f"柜体 {item_id} 的抽屉面板尺寸不为正")

        kind = material.kind
        parts: list[Part] = [
            Part(f"{item_id}-side", "side", "侧板", material.id, kind, body, depth, 2, ("bottom",), True),
            Part(f"{item_id}-top", "top_plate", "顶板", material.id, kind, inner_width, depth, 1, ("bottom",)),
            Part(f"{item_id}-bottom", "bottom_plate", "底板", material.id, kind, inner_width, depth, 1, ("bottom",)),
            Part(f"{item_id}-back", "back_panel", "背板", material.id, kind, inner_width, body, 1, ()),
        ]
        if shelf_count > 0:
            parts.append(
                Part(f"{item_id}-shelf", "shelf", "层板", material.id, kind, inner_width, shelf_depth, shelf_count, ("bottom",))
            )
        if door_count > 0:
            parts.append(
                Part(f"{item_id}-door", "door", "门板", material.id, kind, door_width, door_height, door_count, ALL_SIDES, True)
            )
        if drawer_count > 0:
            parts.append(
                Part(
                    f"{item_id}-drawer",
                    "drawer_front",
                    "抽屉面板",
                    material.id,
                    kind,
                    width - 2.0 * drawer_gap,
                    DRAWER_FACE_HEIGHT,
                    drawer_count,
                    ALL_SIDES,
                    True,
                )
            )
        if floor_clearance > 0:
            parts.append(
                Part(f"{item_id}-leg", "leg", "支脚", material.id, kind, LEG_WIDTH, floor_clearance, 4, ())
            )
        elif kick is not None:
            parts.append(
                Part(
                    f"{item_id}-kick",
                    "kick_strip",
                    "铝合金踢脚条",
                    kick.id,
                    "aluminum",
                    width,
                    KICK_PROFILE_WIDTH,
                    1,
                    (),
                    False,
                    kick_mass_per_m(),
                )
            )
        else:
            parts.append(
                Part(f"{item_id}-plinth", "plinth", "踢脚板", material.id, kind, width, PLINTH_HEIGHT, 1, ("top",))
            )
        if top_material is not None:
            band = ("bottom", "left", "right") if top_material.is_board else ()
            parts.append(
                Part(
                    f"{item_id}-worktop",
                    "worktop",
                    "台面",
                    top_material.id,
                    top_material.kind,
                    width,
                    depth + TOP_OVERHANG,
                    1,
                    band,
                    True,
                )
            )
            if wet:
                splash_band = ("top",) if top_material.is_board else ()
                parts.append(
                    Part(
                        f"{item_id}-backsplash",
                        "backsplash",
                        "挡水",
                        top_material.id,
                        top_material.kind,
                        width,
                        backsplash_height,
                        1,
                        splash_band,
                    )
                )
        if handrail is not None:
            parts.append(
                Part(
                    f"{item_id}-rail",
                    "handrail_bar",
                    "扶手杆",
                    handrail.material_id,
                    "aluminum",
                    handrail.length,
                    handrail.diameter,
                    1,
                    (),
                    False,
                    tube_mass_per_m(handrail.diameter, handrail.wall),
                )
            )
            if handrail.mounted == "post":
                parts.append(
                    Part(
                        f"{item_id}-post",
                        "handrail_post",
                        "扶手立柱",
                        handrail.material_id,
                        "aluminum",
                        handrail.post_length,
                        handrail.diameter,
                        handrail.support_count,
                        (),
                        False,
                        tube_mass_per_m(handrail.diameter, handrail.wall),
                    )
                )

        geometry = {
            "base_height": base,
            "body_height": body,
            "inner_width": inner_width,
            "door_width": door_width,
            "door_height": door_height,
        }
        return tuple(parts), geometry

    def _table_parts(
        self,
        *,
        item_id: str,
        material: Material,
        top_material: Material | None,
        width: float,
        depth: float,
        height: float,
        apron_height: float,
        leg_width: float,
    ) -> tuple[tuple[Part, ...], dict[str, float]]:
        if top_material is None:  # pragma: no cover - 上层已校验
            raise DesignError(f"餐桌 {item_id} 缺少台面材料")
        top_thickness = top_material.thickness
        leg_height = height - top_thickness
        long_span = width - 2.0 * leg_width
        short_span = depth - 2.0 * leg_width
        if min(leg_height, long_span, short_span) <= 0:
            raise DesignError(f"餐桌 {item_id} 的桌腿或横撑尺寸不为正")
        kind = material.kind
        parts = (
            Part(f"{item_id}-worktop", "worktop", "台面", top_material.id, top_material.kind, width, depth, 1, ("bottom", "left", "right"), True),
            Part(f"{item_id}-leg", "leg", "桌腿", material.id, kind, leg_height, leg_width, 4, ("bottom", "top")),
            Part(f"{item_id}-stretcher-long", "stretcher_long", "长横撑", material.id, kind, long_span, apron_height, 2, ("bottom",)),
            Part(f"{item_id}-stretcher-short", "stretcher_short", "短横撑", material.id, kind, short_span, apron_height, 2, ("bottom",)),
        )
        geometry = {
            "base_height": 0.0,
            "body_height": leg_height,
            "inner_width": long_span,
            "door_width": 0.0,
            "door_height": 0.0,
        }
        return parts, geometry

    # ---- 开孔 -----------------------------------------------------------
    @staticmethod
    def _holes(
        *,
        item_id: str,
        parts: Sequence[Part],
        handle_type: str,
        handle_length: float,
        hinge_count: int,
        drain_hole_diameter: float,
        cable_hole_diameter: float,
        wet: bool,
        cable: bool,
    ) -> tuple[tuple[Hole, ...], tuple[Opening, ...]]:
        by_key = {part.key: part for part in parts}
        holes: list[Hole] = []
        openings: list[Opening] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        door = by_key.get("door")
        drawer = by_key.get("drawer_front")
        worktop = by_key.get("worktop")

        if handle_type != "none" and handle_length > 0:
            half = max(handle_length / 2.0 - HANDLE_HOLE_INSET, 1.0)
            if door is not None:
                x = door.length - HANDLE_EDGE_OFFSET
                centre = door.width / 2.0
                add(door, x, centre - half, HANDLE_HOLE_DIAMETER, "handle")
                add(door, x, centre + half, HANDLE_HOLE_DIAMETER, "handle")
            if drawer is not None:
                centre = drawer.length / 2.0
                y = drawer.width / 2.0
                add(drawer, centre - half, y, HANDLE_HOLE_DIAMETER, "handle")
                add(drawer, centre + half, y, HANDLE_HOLE_DIAMETER, "handle")

        if door is not None and hinge_count > 0:
            if hinge_count == 1:
                positions = [door.width / 2.0]
            else:
                step = (door.width - 2.0 * HINGE_HOLE_INSET) / (hinge_count - 1)
                positions = [HINGE_HOLE_INSET + step * index for index in range(hinge_count)]
            for y in positions:
                add(door, HINGE_HOLE_X, y, HINGE_HOLE_DIAMETER, "hinge")

        if worktop is not None and wet:
            centre_x = worktop.length / 2.0
            centre_y = worktop.width / 2.0
            opening_length = worktop.length * BASIN_LENGTH_RATIO
            opening_width = worktop.width * BASIN_DEPTH_RATIO
            openings.append(
                Opening(
                    "O1",
                    worktop.id,
                    centre_x - opening_length / 2.0,
                    centre_y - opening_width / 2.0,
                    opening_length,
                    opening_width,
                    "basin",
                )
            )
            add(worktop, centre_x, centre_y, drain_hole_diameter, "drain")

        if worktop is not None and cable:
            add(worktop, worktop.length / 2.0, worktop.width - CABLE_HOLE_MARGIN, cable_hole_diameter, "cable")

        by_id = {part.id: part for part in parts}
        for hole in holes:
            part = by_id[hole.part_id]
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的纵向范围")
        for opening in openings:
            part = by_id[opening.part_id]
            if opening.x < -1e-9 or opening.x + opening.length > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的开孔 {opening.id} 超出部件 {part.key} 的横向范围")
            if opening.y < -1e-9 or opening.y + opening.width > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的开孔 {opening.id} 超出部件 {part.key} 的纵向范围")
        return tuple(holes), tuple(openings)
