"""办公家具工艺引擎：设计 → 桌类/柜类/屏风的下料部件、开孔与五金数量。

桌类拆成台面 + 两侧板 + 前挡板，柜类拆成顶底板 + 侧板 + 背板 + 门板 + 层板 + 抽屉面板，
屏风拆成铝框（按米）+ 布面板（按面积）+ 台面挂板，工作站拆成台面 + 屏风布面板 + 走线槽。
走线孔开在台面上，32 mm 系统孔开在柜体两侧板上，铰链孔开在门板上。
"""

from __future__ import annotations

from typing import Any, Mapping

from .model import (
    CATEGORY_SPEC,
    DESK_STRUCTURES,
    HANGING_BOARD_HEIGHT_MM,
    SCREEN_FRAME_RAIL_MM,
    SCREEN_STRUCTURES,
    DesignError,
    Hole,
    Item,
    Material,
    Part,
    load_materials,
)

ALL_SIDES = ("top", "bottom", "left", "right")
SIDE_MARGIN = 32.0
DRAWER_FACE_HEIGHT = 150.0
HINGE_HOLE_DIAMETER = 35.0
HINGE_HOLE_X = 50.0
HINGE_HOLE_INSET = 120.0
SHAKER_GAP = 3.0
SHELF_DEPTH_SETBACK = 30.0
FLOOR_CLEARANCE = 120.0


class OfficeFurnitureProcessEngine:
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
        structure = str(spec["structure"])

        material_id = str(raw["material"])
        if material_id not in materials:
            raise DesignError(f"单件 {item_id} 引用了不存在的材料 {material_id}")
        material = materials[material_id]

        quantity = int(raw["quantity"])
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")

        width = float(raw["width_mm"])
        depth = float(raw["depth_mm"])
        height = float(raw["height_mm"])
        if min(width, depth, height) <= 0:
            raise DesignError(f"单件 {item_id} 的宽高深必须为正")

        beam_height = float(raw.get("beam_height_mm", 0.0))
        if beam_height < 0:
            raise DesignError(f"单件 {item_id} 的横梁高不能为负")
        shelf_count = int(raw.get("shelf_count", 0))
        if shelf_count < 0:
            raise DesignError(f"单件 {item_id} 的层板数不能为负")

        corner_radius = float(raw.get("corner_radius_mm", 0.0))
        if corner_radius < 0:
            raise DesignError(f"单件 {item_id} 的倒圆半径不能为负")

        cable = raw.get("cable") or {}
        cable_count = int(cable.get("holes", 0))
        cable_diameter = float(cable.get("diameter_mm", 0.0))
        cable_margin = float(cable.get("edge_margin_mm", 0.0))
        if cable_count < 0:
            raise DesignError(f"单件 {item_id} 的走线孔数量不能为负")
        if cable_count > 0 and (cable_diameter <= 0 or cable_margin < 0):
            raise DesignError(f"单件 {item_id} 的走线孔孔径必须为正、边距不能为负")

        screen = raw.get("screen") or {}
        screen_width = float(screen.get("width_mm", 0.0))
        screen_height = float(screen.get("height_mm", 0.0))
        module_width = float(screen.get("module_width_mm", 0.0))
        module_count = int(screen.get("module_count", 0))
        if structure in SCREEN_STRUCTURES:
            if min(screen_width, screen_height, module_width) <= 0 or module_count < 1:
                raise DesignError(f"单件 {item_id} 的屏风尺寸与模块数必须为正")

        load = raw.get("load") or {}
        shelf_load = float(load.get("shelf_load_kg", 0.0))
        open_drawers = int(load.get("open_drawers", 0))
        counterweight = float(load.get("counterweight_kg", 0.0))
        if shelf_load < 0 or open_drawers < 0 or counterweight < 0:
            raise DesignError(f"单件 {item_id} 的承载、开启数与配重不能为负")

        hardware = raw.get("hardware") or {}
        pitch = float(hardware.get("system_hole_spacing_mm", 0.0))
        offset = float(hardware.get("system_hole_offset_mm", 0.0))
        hole_diameter = float(hardware.get("system_hole_diameter_mm", 0.0))
        hinge_count = int(hardware.get("hinge_count", 0))
        drawer_count = int(hardware.get("drawer_count", 0))
        drawer_depth = float(hardware.get("drawer_depth_mm", 0.0))
        slide_length = float(hardware.get("slide_length_mm", 0.0))
        if structure == "cabinet":
            if pitch <= 0 or offset <= 0 or hole_diameter <= 0:
                raise DesignError(f"单件 {item_id} 的 32 mm 系统孔参数必须为正")
            if hinge_count < 0 or drawer_count < 0:
                raise DesignError(f"单件 {item_id} 的铰链数与抽屉数不能为负")
            if drawer_count > 0 and min(drawer_depth, slide_length) <= 0:
                raise DesignError(f"单件 {item_id} 的抽屉深度与滑轨长度必须为正")

        lift = raw.get("lift") or {}
        lift_stroke = float(lift.get("stroke_mm", 0.0))
        lift_min = float(lift.get("min_height_mm", 0.0))
        lift_max = float(lift.get("max_height_mm", 0.0))
        lift_speed = float(lift.get("speed_mm_per_s", 0.0))
        lift_load = float(lift.get("load_kg", 0.0))
        if spec.get("lift") and min(lift_stroke, lift_min, lift_max, lift_speed, lift_load) <= 0:
            raise DesignError(f"单件 {item_id} 的升降参数必须为正")

        frame = self._aux_material(raw.get("frame_material"), materials, "aluminum", item_id, "铝合金型材")
        fabric = self._aux_material(raw.get("fabric_material"), materials, "fabric", item_id, "布艺")
        if structure in SCREEN_STRUCTURES and (frame is None or fabric is None):
            raise DesignError(f"单件 {item_id} 的屏风需要同时给出铝型材与布艺材料")

        if structure == "desk":
            parts = self._desk_parts(item_id, category, material, width, depth, height)
            frame_length = 0.0
        elif structure == "workstation":
            parts = self._workstation_parts(item_id, material, fabric, width, depth, screen_height)
            # 铝型材 = 屏风框周长 + 沿台面宽的走线槽
            frame_length = 2.0 * (width + screen_height) + width
        elif structure == "screen":
            parts = self._screen_parts(item_id, material, fabric, module_width, module_count, screen_height)
            frame_length = 2.0 * (module_width + screen_height) * module_count
        elif structure == "cabinet":
            parts = self._cabinet_parts(item_id, material, width, depth, height, shelf_count, drawer_count)
            frame_length = 0.0
        else:  # pragma: no cover - 结构由品类表约束
            raise DesignError(f"单件 {item_id} 的结构未知：{structure}")

        holes = self._holes(
            item_id=item_id,
            structure=structure,
            parts=parts,
            cable_count=cable_count,
            cable_diameter=cable_diameter,
            system_pitch=pitch,
            system_offset=offset,
            system_diameter=hole_diameter,
            hinge_count=hinge_count,
        )

        used: list[Material] = [material]
        for extra in (frame, fabric):
            if extra is not None and extra.id not in {row.id for row in used}:
                used.append(extra)

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            structure=structure,
            material=material,
            materials=tuple(used),
            quantity=quantity,
            width=width,
            depth=depth,
            height=height,
            beam_height=beam_height,
            shelf_count=shelf_count,
            parts=parts,
            holes=holes,
            cable_hole_count=cable_count,
            cable_hole_diameter=cable_diameter,
            cable_hole_edge_margin=cable_margin,
            screen_width=screen_width,
            screen_height=screen_height,
            module_width=module_width,
            module_count=module_count,
            shelf_load_kg=shelf_load,
            open_drawers=open_drawers,
            counterweight_kg=counterweight,
            system_hole_spacing=pitch,
            system_hole_offset=offset,
            system_hole_diameter=hole_diameter,
            hinge_count=hinge_count,
            drawer_count=drawer_count,
            drawer_depth=drawer_depth,
            slide_length=slide_length,
            corner_radius=corner_radius,
            lift_stroke=lift_stroke,
            lift_min_height=lift_min,
            lift_max_height=lift_max,
            lift_speed=lift_speed,
            lift_load=lift_load,
            frame_length_mm=frame_length,
        )

    @staticmethod
    def _aux_material(
        material_id: Any,
        materials: Mapping[str, Material],
        kind: str,
        item_id: str,
        label: str,
    ) -> Material | None:
        if material_id is None:
            return None
        material = materials.get(str(material_id))
        if material is None:
            raise DesignError(f"单件 {item_id} 引用了不存在的{label}材料 {material_id}")
        if material.kind != kind:
            raise DesignError(f"单件 {item_id} 的{label}材料 {material.id} 类型应为 {kind}")
        return material

    # ---- 部件 -----------------------------------------------------------
    @staticmethod
    def _desk_parts(item_id: str, category: str, material: Material, width: float, depth: float, height: float) -> tuple[Part, ...]:
        thickness = material.thickness
        spec = CATEGORY_SPEC[category]
        side_height = height - thickness
        front_height = height - thickness if spec.get("full_front") else height - thickness - FLOOR_CLEARANCE
        front_length = width - 2.0 * thickness
        if min(side_height, front_height, front_length) <= 0:
            raise DesignError(f"桌类 {item_id} 的侧板或前挡板尺寸不为正")
        return (
            Part(f"{item_id}-top", "worktop", "台面", material.id, material.kind, width, depth, 1, ALL_SIDES, (), material.kind in ("melamine", "hpl")),
            Part(f"{item_id}-side-left", "left_side", "左侧板", material.id, material.kind, depth, side_height, 1, ("left",)),
            Part(f"{item_id}-side-right", "right_side", "右侧板", material.id, material.kind, depth, side_height, 1, ("right",)),
            Part(f"{item_id}-front", "front_panel", "前挡板", material.id, material.kind, front_length, front_height, 1, ("top", "bottom")),
        )

    @staticmethod
    def _workstation_parts(
        item_id: str,
        material: Material,
        fabric: Material | None,
        width: float,
        depth: float,
        screen_height: float,
    ) -> tuple[Part, ...]:
        if fabric is None:  # pragma: no cover - 上层已校验
            raise DesignError(f"工作站 {item_id} 缺少布艺材料")
        panel_height = screen_height - 2.0 * SCREEN_FRAME_RAIL_MM
        if panel_height <= 0:
            raise DesignError(f"工作站 {item_id} 的屏风高度放不下布面（需大于 {2 * SCREEN_FRAME_RAIL_MM:g} mm）")
        return (
            Part(f"{item_id}-top", "worktop", "台面", material.id, material.kind, width, depth, 1, ALL_SIDES, (), material.kind in ("melamine", "hpl")),
            Part(f"{item_id}-screen", "screen_panel", "屏风布面板", fabric.id, "fabric", width, panel_height, 1),
        )

    @staticmethod
    def _screen_parts(
        item_id: str,
        material: Material,
        fabric: Material | None,
        module_width: float,
        module_count: int,
        screen_height: float,
    ) -> tuple[Part, ...]:
        if fabric is None:  # pragma: no cover - 上层已校验
            raise DesignError(f"屏风 {item_id} 缺少布艺材料")
        panel_height = screen_height - 2.0 * SCREEN_FRAME_RAIL_MM
        if panel_height <= 0:
            raise DesignError(f"屏风 {item_id} 的高度放不下布面（需大于 {2 * SCREEN_FRAME_RAIL_MM:g} mm）")
        return (
            Part(
                f"{item_id}-hang",
                "hanging_board",
                "台面挂板",
                material.id,
                material.kind,
                module_width,
                HANGING_BOARD_HEIGHT_MM,
                module_count,
                ALL_SIDES,
                (),
                material.kind in ("melamine", "hpl"),
            ),
            Part(f"{item_id}-fabric", "screen_panel", "屏风布面板", fabric.id, "fabric", module_width, panel_height, module_count),
        )

    @staticmethod
    def _cabinet_parts(
        item_id: str,
        material: Material,
        width: float,
        depth: float,
        height: float,
        shelf_count: int,
        drawer_count: int,
    ) -> tuple[Part, ...]:
        thickness = material.thickness
        kind = material.kind
        steel = kind == "steel"
        side_height = height - 2.0 * thickness
        inner_width = width - 2.0 * thickness
        shelf_depth = depth - SHELF_DEPTH_SETBACK
        door_width = (inner_width - SHAKER_GAP) / 2.0
        if min(side_height, inner_width, shelf_depth, door_width) <= 0:
            raise DesignError(f"柜体 {item_id} 的内部尺寸不为正")
        parts = [
            Part(f"{item_id}-top", "top_plate", "顶板", material.id, kind, width, depth, 1, ("left", "right"), ("left", "right") if steel else ()),
            Part(f"{item_id}-bottom", "bottom_plate", "底板", material.id, kind, width, depth, 1, ("left", "right"), ("left", "right") if steel else ()),
            Part(f"{item_id}-side-left", "left_side", "左侧板", material.id, kind, depth, side_height, 1, ("left",), ("top", "bottom") if steel else ()),
            Part(f"{item_id}-side-right", "right_side", "右侧板", material.id, kind, depth, side_height, 1, ("right",), ("top", "bottom") if steel else ()),
            Part(f"{item_id}-back", "back_panel", "背板", material.id, kind, inner_width, side_height, 1, (), ("left", "right") if steel else ()),
        ]
        if shelf_count > 0:
            parts.append(
                Part(f"{item_id}-shelf", "shelf", "层板", material.id, kind, inner_width, shelf_depth, shelf_count, ("left", "right"))
            )
        parts.append(
            Part(
                f"{item_id}-door",
                "door",
                "门板",
                material.id,
                kind,
                door_width,
                side_height,
                2,
                ALL_SIDES,
                ("left", "right") if steel else (),
                kind in ("melamine", "hpl"),
            )
        )
        if drawer_count > 0:
            parts.append(
                Part(
                    f"{item_id}-drawer",
                    "drawer_front",
                    "抽屉面板",
                    material.id,
                    kind,
                    inner_width,
                    DRAWER_FACE_HEIGHT,
                    drawer_count,
                    ("top", "bottom"),
                )
            )
        return tuple(parts)

    # ---- 开孔 -----------------------------------------------------------
    @staticmethod
    def _holes(
        *,
        item_id: str,
        structure: str,
        parts: tuple[Part, ...],
        cable_count: int,
        cable_diameter: float,
        system_pitch: float,
        system_offset: float,
        system_diameter: float,
        hinge_count: int,
    ) -> tuple[Hole, ...]:
        by_key = {part.key: part for part in parts}
        holes: list[Hole] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        if structure in DESK_STRUCTURES and cable_count > 0:
            top = by_key["worktop"]
            for index in range(cable_count):
                x = top.length * (index + 0.5) / cable_count
                add(top, x, top.width / 2.0, cable_diameter, "cable")

        if structure == "cabinet":
            for key in ("left_side", "right_side"):
                panel = by_key[key]
                y = SIDE_MARGIN
                while y <= panel.width - SIDE_MARGIN + 1e-9:
                    add(panel, system_offset, y, system_diameter, "system")
                    y += system_pitch
            door = by_key["door"]
            if hinge_count > 0:
                if hinge_count == 1:
                    positions = [door.width / 2.0]
                else:
                    step = (door.width - 2.0 * HINGE_HOLE_INSET) / (hinge_count - 1)
                    positions = [HINGE_HOLE_INSET + step * index for index in range(hinge_count)]
                for y in positions:
                    add(door, HINGE_HOLE_X, y, HINGE_HOLE_DIAMETER, "hinge")

        for hole in holes:
            part = next(part for part in parts if part.id == hole.part_id)
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的纵向范围")
        return tuple(holes)
