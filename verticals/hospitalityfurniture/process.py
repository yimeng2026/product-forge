"""酒店家具工艺引擎：设计 → 多材料下料部件、饰面面数、开孔与行李架/洗手台参数。

柜体板件、门板、台面、挡水、抽屉、酒架与不锈钢管件在这里一次性展开；所有尺寸、
开孔坐标、饰面面积与承重梁参数都只算一次，后续阶段只读这份数据。
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from .model import (
    BOARD_KINDS,
    CATEGORY_SPEC,
    DOOR_GAP_MM,
    DRAWER_FRONT_HEIGHT,
    DRAWER_SIDE_HEIGHT,
    EDGE_SIDES,
    TOP_KINDS,
    Basin,
    DesignError,
    Hole,
    Item,
    Material,
    Opening,
    Part,
    Rack,
    door_height,
    drawer_depth,
    load_materials,
    required_hinge_count,
    side_height,
)

HINGE_CUP_DIAMETER = 35.0
HINGE_INSET = 22.5
HANDLE_DIAMETER = 5.0
SHELF_PIN_DIAMETER = 5.0
SLIDE_SCREW_DIAMETER = 4.0
LEG_HOLE_DIAMETER = 8.0
DRAIN_DIAMETER = 50.0
TOE_KICK_HEIGHT = 80.0
RACK_SPAN_MARGIN = 120.0
RACK_TUBE_DEVELOPED_FACTOR = math.pi

VENEER_FACE_MAP = {"none": 0, "front": 1, "both": 2}


class HospitalityFurnitureProcessEngine:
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

        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        depth = float(raw["depth_mm"])
        quantity = int(raw["quantity"])
        if min(width, height, depth) <= 0:
            raise DesignError(f"单件 {item_id} 的宽高深必须为正")
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")

        body = self._material(raw.get("body"), materials, item_id, "柜体材料")
        door = self._material(raw.get("door"), materials, item_id, "门板材料")
        veneer = self._material(raw.get("veneer"), materials, item_id, "饰面材料")
        top = self._material(raw.get("top"), materials, item_id, "台面材料")
        steel = self._material(raw.get("steel"), materials, item_id, "不锈钢材料")
        assert body is not None and door is not None and veneer is not None
        if body.kind not in BOARD_KINDS:
            raise DesignError(f"单件 {item_id} 的柜体材料必须是阻燃板或防火板")
        if door.kind not in BOARD_KINDS:
            raise DesignError(f"单件 {item_id} 的门板材料必须是阻燃板或防火板")
        if veneer.kind != "veneer":
            raise DesignError(f"单件 {item_id} 的饰面材料必须是木饰面")
        if spec["top"] == "required":
            if top is None:
                raise DesignError(f"单件 {item_id} 的品类 {category} 必须有台面材料")
            if top.kind not in TOP_KINDS:
                raise DesignError(f"单件 {item_id} 的台面材料必须是人造石、阻燃板或防火板")
        elif top is not None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 没有独立台面")
        if spec["basin"] and (top is None or top.kind != "solid_surface"):
            raise DesignError(f"洗手台 {item_id} 的台面必须用人造石")
        if spec["rack"]:
            if steel is None:
                raise DesignError(f"行李架 {item_id} 必须给出不锈钢材料")
            if steel.kind != "stainless":
                raise DesignError(f"行李架 {item_id} 的管件材料必须是不锈钢")
        elif steel is not None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不使用不锈钢管件")

        shelf_count = int(raw["shelf_count"])
        door_count = int(raw["door_count"])
        drawer_count = int(raw["drawer_count"])
        if min(shelf_count, door_count, drawer_count) < 0:
            raise DesignError(f"单件 {item_id} 的层板、门与抽屉数量不能为负")
        if spec["rack"] and (door_count or drawer_count or shelf_count):
            raise DesignError(f"行李架 {item_id} 不能声明门、抽屉或层板")
        if spec["wine"] and door_count < 1:
            raise DesignError(f"酒柜 {item_id} 至少要有 1 扇门")

        faces_key = str(raw["veneer_faces"])
        if faces_key not in VENEER_FACE_MAP:
            raise DesignError(f"单件 {item_id} 的饰面面数声明未知：{faces_key}")
        veneer_faces = VENEER_FACE_MAP[faces_key]

        edge_band = float(raw["edge_band_mm"])
        if edge_band <= 0:
            raise DesignError(f"单件 {item_id} 的封边条厚度必须为正")
        abrasion = int(raw["abrasion_cycles"])
        stain = int(raw["stain_grade"])
        if abrasion < 0 or not 1 <= stain <= 5:
            raise DesignError(f"单件 {item_id} 的耐磨转数或耐污等级不合法")

        ground_clearance = float(raw["ground_clearance_mm"])
        if ground_clearance < 0:
            raise DesignError(f"单件 {item_id} 的离地高度不能为负")
        moisture_pad = bool(raw["moisture_pad"])
        moisture_class = str(raw["moisture_class"])
        if moisture_class not in ("W1", "W2", "W3"):
            raise DesignError(f"单件 {item_id} 的防潮等级未知：{moisture_class}")

        hardware = raw["hardware"]
        hinge_count = int(hardware["hinge_count"])
        handle_pitch = float(hardware["handle_pitch_mm"])
        slide_length = float(hardware["slide_length_mm"])
        if min(hinge_count, handle_pitch, slide_length) < 0:
            raise DesignError(f"单件 {item_id} 的五金参数不能为负")

        basin = self._basin(raw.get("countertop"), item_id, category, top, width, depth)
        backsplash_height = float(raw["countertop"]["backsplash_height_mm"]) if basin is not None else 0.0
        if basin is not None and backsplash_height <= 0:
            raise DesignError(f"洗手台 {item_id} 的挡水高度必须为正")
        rack = self._rack(raw.get("rack"), item_id, category, steel, width)
        wine_rows, wine_bottles, glass_door = self._wine(raw.get("wine"), item_id, category)

        parts = self._parts(
            item_id, category, structure, width, height, depth,
            body, door, top, steel, shelf_count, door_count, drawer_count,
            veneer_faces, ground_clearance, rack, wine_rows, backsplash_height,
        )
        holes, openings = self._holes(
            item_id, category, parts, door_count, drawer_count, shelf_count,
            handle_pitch, basin, rack,
        )

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            structure=structure,
            quantity=quantity,
            width=width,
            height=height,
            depth=depth,
            body=body,
            door=door,
            veneer=veneer,
            top=top,
            steel=steel,
            shelf_count=shelf_count,
            door_count=door_count,
            drawer_count=drawer_count,
            veneer_faces=veneer_faces,
            edge_band=edge_band,
            abrasion_cycles=abrasion,
            stain_grade=stain,
            ground_clearance=ground_clearance,
            moisture_pad=moisture_pad,
            moisture_class=moisture_class,
            hinge_count=hinge_count,
            handle_pitch=handle_pitch,
            slide_length=slide_length,
            parts=parts,
            holes=holes,
            openings=openings,
            basin=basin,
            rack=rack,
            wine_rows=wine_rows,
            wine_bottles=wine_bottles,
            glass_door=glass_door,
        )

    @staticmethod
    def _material(raw: Any, materials: dict[str, Material], item_id: str, label: str) -> Material | None:
        if raw is None:
            return None
        ref = str(raw)
        if ref not in materials:
            raise DesignError(f"单件 {item_id} 的{label}引用了不存在的材料 {ref}")
        return materials[ref]

    @staticmethod
    def _basin(raw: Mapping[str, Any] | None, item_id: str, category: str, top: Material | None, width: float, depth: float) -> Basin | None:
        if raw is None:
            if CATEGORY_SPEC[category]["basin"]:
                raise DesignError(f"洗手台 {item_id} 缺少洗手盆开孔参数")
            return None
        if not CATEGORY_SPEC[category]["basin"]:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许洗手盆开孔")
        basin = Basin(float(raw["basin_width_mm"]), float(raw["basin_height_mm"]), float(raw["basin_setback_mm"]))
        if min(basin.width, basin.height) <= 0 or basin.setback < 0:
            raise DesignError(f"洗手台 {item_id} 的盆孔尺寸必须为正")
        if top is None:
            raise DesignError(f"洗手台 {item_id} 没有台面")
        if basin.width >= width or basin.height >= depth:
            raise DesignError(f"洗手台 {item_id} 的盆孔超出 台面")
        return basin

    @staticmethod
    def _rack(raw: Mapping[str, Any] | None, item_id: str, category: str, steel: Material | None, width: float) -> Rack | None:
        if raw is None:
            if CATEGORY_SPEC[category]["rack"]:
                raise DesignError(f"行李架 {item_id} 缺少承重参数")
            return None
        if not CATEGORY_SPEC[category]["rack"]:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许行李架参数")
        assert steel is not None
        span = width - RACK_SPAN_MARGIN
        if span <= 0:
            raise DesignError(f"行李架 {item_id} 的跨距不为正")
        rack = Rack(
            tube_diameter=float(raw["tube_diameter_mm"]),
            tube_wall=float(raw["tube_wall_mm"]),
            tube_count=int(raw["tube_count"]),
            span=span,
            rated_load_kg=float(raw["rated_load_kg"]),
        )
        if min(rack.tube_diameter, rack.tube_wall, rack.rated_load_kg) <= 0:
            raise DesignError(f"行李架 {item_id} 的管径、壁厚与载荷必须为正")
        if rack.tube_count < 2:
            raise DesignError(f"行李架 {item_id} 的承重管至少 2 根")
        if abs(rack.tube_wall - steel.thickness) > 1e-9:
            raise DesignError(f"行李架 {item_id} 的管壁厚必须与不锈钢材料厚度一致")
        if rack.tube_wall * 2 >= rack.tube_diameter:
            raise DesignError(f"行李架 {item_id} 的管壁厚过大")
        if rack.moment_inertia <= 0:
            raise DesignError(f"行李架 {item_id} 的截面惯性矩不为正")
        return rack

    @staticmethod
    def _wine(raw: Mapping[str, Any] | None, item_id: str, category: str) -> tuple[int, int, bool]:
        if raw is None:
            if CATEGORY_SPEC[category]["wine"]:
                raise DesignError(f"酒柜 {item_id} 缺少酒架参数")
            return 0, 0, False
        if not CATEGORY_SPEC[category]["wine"]:
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许酒架参数")
        rows = int(raw["rack_rows"])
        bottles = int(raw["bottle_capacity"])
        if rows < 1 or bottles < 1:
            raise DesignError(f"酒柜 {item_id} 的酒架格数与容量必须为正")
        return rows, bottles, bool(raw["glass_door"])

    def _parts(
        self,
        item_id: str,
        category: str,
        structure: str,
        width: float,
        height: float,
        depth: float,
        body: Material,
        door: Material,
        top: Material | None,
        steel: Material | None,
        shelf_count: int,
        door_count: int,
        drawer_count: int,
        veneer_faces: int,
        ground_clearance: float,
        rack: Rack | None,
        wine_rows: int,
        backsplash_height: float = 0.0,
    ) -> tuple[Part, ...]:
        if structure == "rack":
            return self._rack_parts(item_id, width, depth, body, steel, rack, veneer_faces)
        if structure == "table":
            return self._table_parts(item_id, width, height, depth, body, door, top, drawer_count, veneer_faces)
        return self._cabinet_parts(
            item_id, category, width, height, depth, body, door, top,
            shelf_count, door_count, drawer_count, veneer_faces, ground_clearance, wine_rows, backsplash_height,
        )

    @staticmethod
    def _cabinet_parts(
        item_id: str,
        category: str,
        width: float,
        height: float,
        depth: float,
        body: Material,
        door: Material,
        top: Material | None,
        shelf_count: int,
        door_count: int,
        drawer_count: int,
        veneer_faces: int,
        ground_clearance: float,
        wine_rows: int,
        backsplash_height: float = 0.0,
    ) -> tuple[Part, ...]:
        top_material = top if top is not None else body
        side = side_height(height, ground_clearance, top_material.thickness)
        if side < 200.0:
            raise DesignError(f"单件 {item_id} 的柜体侧板高度不为正")
        parts: list[Part] = []
        if top is not None:
            faces = veneer_faces if top.is_board else 0
            edges = EDGE_SIDES if top.is_board else ()
            parts.append(Part(f"{item_id}-countertop", "countertop", "台面", width, depth, top.id, edges, faces))
            if backsplash_height > 0:
                parts.append(Part(f"{item_id}-backsplash", "backsplash", "后挡水", width, backsplash_height, top.id))
        else:
            parts.append(Part(f"{item_id}-top", "top_plate", "顶板", width, depth, body.id, EDGE_SIDES))
        parts.append(Part(f"{item_id}-bottom", "bottom_plate", "底板", width, depth, body.id, EDGE_SIDES))
        parts.append(Part(f"{item_id}-left", "left_side", "左侧板", depth, side, body.id, ("left", "right")))
        parts.append(Part(f"{item_id}-right", "right_side", "右侧板", depth, side, body.id, ("left", "right")))
        parts.append(Part(f"{item_id}-back", "back_panel", "背板", width, side, body.id, ("left", "right")))
        if ground_clearance > 0:
            parts.append(Part(f"{item_id}-toe", "toe_kick", "踢脚板", width, TOE_KICK_HEIGHT, body.id, EDGE_SIDES))
        for index in range(1, shelf_count + 1):
            length = width - 40.0
            breadth = depth - 30.0
            if min(length, breadth) <= 0:
                raise DesignError(f"单件 {item_id} 的层板尺寸不为正")
            parts.append(Part(f"{item_id}-shelf-{index}", f"shelf_{index}", "层板", length, breadth, body.id, EDGE_SIDES))
        if door_count:
            door_width = (width - (door_count - 1) * DOOR_GAP_MM - 2 * DOOR_GAP_MM) / door_count
            height_door = door_height(side)
            if door_width <= 0 or height_door <= 0:
                raise DesignError(f"单件 {item_id} 的门板尺寸不为正")
            for index in range(1, door_count + 1):
                parts.append(
                    Part(f"{item_id}-door-{index}", f"door_{index}", "门板", door_width, height_door, door.id, EDGE_SIDES, veneer_faces)
                )
        for index in range(1, drawer_count + 1):
            parts.extend(
                HospitalityFurnitureProcessEngine._drawer_parts(
                    item_id, f"drawer_{index}", width, depth, body, door, veneer_faces
                )
            )
        for index in range(1, wine_rows + 1):
            length = width - 60.0
            breadth = depth - 80.0
            if min(length, breadth) <= 0:
                raise DesignError(f"酒柜 {item_id} 的酒架尺寸不为正")
            parts.append(Part(f"{item_id}-wine-{index}", f"wine_{index}", "酒架层板", length, breadth, body.id, EDGE_SIDES))
        if category == "console" and ground_clearance >= 40.0:
            for index in range(1, 5):
                parts.append(Part(f"{item_id}-leg-{index}", f"leg_{index}", "支脚", 60.0, ground_clearance, body.id))
        return tuple(parts)

    @staticmethod
    def _table_parts(
        item_id: str,
        width: float,
        height: float,
        depth: float,
        body: Material,
        door: Material,
        top: Material | None,
        drawer_count: int,
        veneer_faces: int,
    ) -> tuple[Part, ...]:
        assert top is not None
        leg_height = height - top.thickness - 20.0
        if leg_height < 200.0:
            raise DesignError(f"书桌 {item_id} 的桌腿高度不为正")
        faces = veneer_faces if top.is_board else 0
        edges = EDGE_SIDES if top.is_board else ()
        parts: list[Part] = [
            Part(f"{item_id}-countertop", "countertop", "台面", width, depth, top.id, edges, faces),
            Part(f"{item_id}-leg-left", "leg_left", "左桌腿", depth, leg_height, body.id, ("left", "right")),
            Part(f"{item_id}-leg-right", "leg_right", "右桌腿", depth, leg_height, body.id, ("left", "right")),
            Part(f"{item_id}-rail", "back_rail", "后横档", width - 120.0, 100.0, body.id, EDGE_SIDES),
        ]
        modesty_width = width - 140.0
        modesty_height = leg_height - 160.0
        if modesty_width > 0 and modesty_height > 100.0:
            parts.append(Part(f"{item_id}-modesty", "modesty_panel", "前挡板", modesty_width, modesty_height, body.id, EDGE_SIDES))
        for index in range(1, drawer_count + 1):
            parts.extend(
                HospitalityFurnitureProcessEngine._drawer_parts(
                    item_id, f"drawer_{index}", width, depth, body, door, veneer_faces
                )
            )
        return tuple(parts)

    @staticmethod
    def _drawer_parts(
        item_id: str,
        prefix: str,
        width: float,
        depth: float,
        body: Material,
        door: Material,
        veneer_faces: int,
    ) -> list[Part]:
        front_length = width - 60.0
        if front_length <= 0:
            raise DesignError(f"单件 {item_id} 的抽屉面板尺寸不为正")
        inner_length = front_length - 26.0
        box_depth = drawer_depth(depth)
        return [
            Part(f"{item_id}-{prefix}-front", f"{prefix}_front", "抽屉面板", front_length, DRAWER_FRONT_HEIGHT, door.id, EDGE_SIDES, veneer_faces),
            Part(f"{item_id}-{prefix}-bottom", f"{prefix}_bottom", "抽屉底板", inner_length, box_depth, body.id),
            Part(f"{item_id}-{prefix}-left", f"{prefix}_left", "抽屉侧板", box_depth, DRAWER_SIDE_HEIGHT, body.id),
            Part(f"{item_id}-{prefix}-right", f"{prefix}_right", "抽屉侧板", box_depth, DRAWER_SIDE_HEIGHT, body.id),
            Part(f"{item_id}-{prefix}-back", f"{prefix}_back", "抽屉后板", inner_length, DRAWER_SIDE_HEIGHT, body.id),
        ]

    @staticmethod
    def _rack_parts(
        item_id: str,
        width: float,
        depth: float,
        body: Material,
        steel: Material | None,
        rack: Rack | None,
        veneer_faces: int,
    ) -> tuple[Part, ...]:
        assert steel is not None and rack is not None
        shelf_length = width - 80.0
        shelf_breadth = depth - 40.0
        if min(shelf_length, shelf_breadth) <= 0:
            raise DesignError(f"行李架 {item_id} 的层板尺寸不为正")
        developed = RACK_TUBE_DEVELOPED_FACTOR * (rack.tube_diameter - rack.tube_wall)
        if developed <= 0:
            raise DesignError(f"行李架 {item_id} 的管件展开宽度不为正")
        parts: list[Part] = [
            Part(f"{item_id}-shelf", "shelf", "层板", shelf_length, shelf_breadth, body.id, EDGE_SIDES, veneer_faces)
        ]
        for index in range(1, rack.tube_count + 1):
            parts.append(Part(f"{item_id}-tube-load-{index}", f"tube_load_{index}", "承重管", rack.span, developed, steel.id))
        for index in range(1, 3):
            parts.append(Part(f"{item_id}-tube-cross-{index}", f"tube_cross_{index}", "横撑管", depth - 40.0, developed, steel.id))
        return tuple(parts)

    def _holes(
        self,
        item_id: str,
        category: str,
        parts: tuple[Part, ...],
        door_count: int,
        drawer_count: int,
        shelf_count: int,
        handle_pitch: float,
        basin: Basin | None,
        rack: Rack | None,
    ) -> tuple[tuple[Hole, ...], tuple[Opening, ...]]:
        by_key = {part.key: part for part in parts}
        holes: list[Hole] = []
        openings: list[Opening] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            radius = diameter / 2.0
            if x - radius < -1e-9 or x + radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔（{kind}）超出部件 {part.key} 的横向范围")
            if y - radius < -1e-9 or y + radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔（{kind}）超出部件 {part.key} 的纵向范围")
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        for index in range(1, door_count + 1):
            part = by_key.get(f"door_{index}")
            if part is None:
                continue
            count = required_hinge_count(category, part.width)
            hinge_x = HINGE_INSET if index % 2 == 1 else part.length - HINGE_INSET
            for position in range(count):
                y = 100.0 if count == 1 else 100.0 + position * (part.width - 200.0) / (count - 1)
                add(part, hinge_x, y, HINGE_CUP_DIAMETER, "hinge")
            for offset in (-handle_pitch / 2.0, handle_pitch / 2.0):
                add(part, part.length / 2.0 + offset, part.width / 2.0, HANDLE_DIAMETER, "handle")

        for index in range(1, drawer_count + 1):
            front = by_key.get(f"drawer_{index}_front")
            if front is not None:
                for offset in (-handle_pitch / 2.0, handle_pitch / 2.0):
                    add(front, front.length / 2.0 + offset, front.width / 2.0, HANDLE_DIAMETER, "handle")
            for side_key in (f"drawer_{index}_left", f"drawer_{index}_right"):
                side = by_key.get(side_key)
                if side is None:
                    continue
                add(side, 30.0, 30.0, SLIDE_SCREW_DIAMETER, "slide")
                add(side, side.length - 30.0, 30.0, SLIDE_SCREW_DIAMETER, "slide")

        if shelf_count:
            pin_count = shelf_count * 2
            for key in ("left_side", "right_side"):
                part = by_key.get(key)
                if part is None:
                    continue
                x = 37.0 if key == "left_side" else part.length - 37.0
                for position in range(pin_count):
                    y = 80.0 + (position + 1) * (part.width - 160.0) / (pin_count + 1)
                    add(part, x, y, SHELF_PIN_DIAMETER, "shelf_pin")

        for key in ("leg_left", "leg_right"):
            part = by_key.get(key)
            if part is None:
                continue
            for x, y in (
                (30.0, 30.0),
                (part.length - 30.0, 30.0),
                (30.0, part.width - 30.0),
                (part.length - 30.0, part.width - 30.0),
            ):
                add(part, x, y, LEG_HOLE_DIAMETER, "leg")

        shelf = by_key.get("shelf")
        if shelf is not None and rack is not None:
            diameter = rack.tube_diameter + 1.0
            for x, y in (
                (60.0, 60.0),
                (shelf.length - 60.0, 60.0),
                (60.0, shelf.width - 60.0),
                (shelf.length - 60.0, shelf.width - 60.0),
            ):
                add(shelf, x, y, diameter, "tube")

        countertop = by_key.get("countertop")
        if countertop is not None and basin is not None:
            x = (countertop.length - basin.width) / 2.0
            y = basin.setback
            opening = Opening(f"O{len(openings) + 1}", countertop.id, x, y, basin.width, basin.height)
            openings.append(opening)
            add(countertop, x + basin.width / 2.0, y + basin.height / 2.0, DRAIN_DIAMETER, "drain")

        return tuple(holes), tuple(openings)
