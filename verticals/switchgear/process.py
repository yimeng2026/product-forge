"""电气成套/配电柜工艺引擎：设计 → 柜体下料板件、元件排布、开孔与铜排。

柜体按结构展开：柜式是前门 + 背板 + 左右侧板 + 顶底板 + 安装板，操作台是台面 +
前后板 + 左右侧板，母线槽是两块侧板 + 上下盖板 + 两块端板。元件按安装面排布，门装
元件在门板上开孔，板装元件在安装板上开孔；铜排与线缆只做参数校验，重量与温升在模型里算。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from .model import (
    CATEGORY_SPEC,
    COMPONENT_SPEC,
    DesignError,
    Busbar,
    Cable,
    Component,
    Hole,
    Item,
    Material,
    Part,
    load_materials,
)

MOUNT_MARGIN = 40.0
MOUNT_TOP = 60.0
DOOR_MARGIN = 60.0
DOOR_TOP = 160.0
ROW_GAP = 70.0
COLUMN_GAP = 80.0
DOOR_GAP = 60.0

COMPONENT_HOLE_DIAMETER = 6.0
HINGE_DIAMETER = 10.0
GROUND_DIAMETER = 8.0
BOLT_DIAMETER = 12.0
HOLE_INSET = 12.0


class SwitchgearProcessEngine:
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

        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        depth = float(raw["depth_mm"])
        quantity = int(raw["quantity"])
        if min(width, height, depth) <= 0:
            raise DesignError(f"单件 {item_id} 的宽高深必须为正")
        if not 1 <= quantity <= 200:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 200 之间")

        voltage = float(raw["voltage_v"])
        if voltage <= 0:
            raise DesignError(f"单件 {item_id} 的额定电压必须为正")

        ip_rating = str(raw["ip_rating"])
        if len(ip_rating) < 3 or not ip_rating.startswith("IP") or not ip_rating[2].isdigit():
            raise DesignError(f"单件 {item_id} 的防护等级格式非法：{ip_rating}")

        clearance = float(raw["clearance_mm"])
        creepage = float(raw["creepage_mm"])
        if clearance < 0 or creepage < 0:
            raise DesignError(f"单件 {item_id} 的电气间隙与爬电距离不能为负")

        pe_busbar = float(raw["pe_busbar_mm2"])
        support_count = int(raw["busbar_support_count"])
        if pe_busbar <= 0:
            raise DesignError(f"单件 {item_id} 的接地铜排截面必须为正")
        if support_count < 1:
            raise DesignError(f"单件 {item_id} 的母线支撑数量至少为 1")

        parts = self._parts(item_id, structure, width, height, depth)
        components = self._components(raw.get("components") or [], item_id, structure, width, height, parts)
        holes = self._holes(item_id, structure, width, height, parts, components)

        busbar = self._busbar(raw.get("busbar"), item_id)
        cable = self._cable(raw.get("cable"), item_id)

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            structure=structure,
            material=material,
            quantity=quantity,
            width=width,
            height=height,
            depth=depth,
            ip_rating=ip_rating,
            gasket=bool(raw.get("gasket", False)),
            voltage=voltage,
            parts=parts,
            holes=holes,
            components=components,
            busbar=busbar,
            cable=cable,
            clearance_mm=clearance,
            creepage_mm=creepage,
            pe_busbar_mm2=pe_busbar,
            support_count=support_count,
        )

    @staticmethod
    def _parts(item_id: str, structure: str, width: float, height: float, depth: float) -> tuple[Part, ...]:
        if structure == "cabinet":
            plate_width = width - 2.0 * MOUNT_MARGIN
            plate_height = height - 2.0 * MOUNT_TOP
            if plate_width <= 0 or plate_height <= 0:
                raise DesignError(f"柜体 {item_id} 的安装板尺寸不为正")
            return (
                Part(f"{item_id}-door", "front_door", "前门", width, height, ("left", "right", "top", "bottom")),
                Part(f"{item_id}-back", "back_panel", "后背板", width, height, ("left", "right", "top", "bottom"), ("left", "right")),
                Part(f"{item_id}-side-left", "left_side", "左侧板", depth, height, ("left", "right"), ("left", "right")),
                Part(f"{item_id}-side-right", "right_side", "右侧板", depth, height, ("left", "right"), ("left", "right")),
                Part(f"{item_id}-top", "top_plate", "顶板", width, depth, ("left", "right", "top", "bottom"), ("left", "right")),
                Part(f"{item_id}-bottom", "bottom_plate", "底板", width, depth, ("left", "right", "top", "bottom"), ("left", "right")),
                Part(f"{item_id}-mount", "mounting_plate", "安装板", plate_width, plate_height),
            )
        if structure == "console":
            body_height = height - 60.0
            if body_height <= 0:
                raise DesignError(f"操作台 {item_id} 的台体高度不为正")
            return (
                Part(f"{item_id}-desktop", "desktop", "台面", width, depth, ("left", "right")),
                Part(f"{item_id}-front", "front_panel", "前面板", width, body_height, ("left", "right"), ("left", "right")),
                Part(f"{item_id}-back", "back_panel", "后板", width, body_height, ("left", "right"), ("left", "right")),
                Part(f"{item_id}-side-left", "left_side", "左侧板", depth, body_height, ("left", "right")),
                Part(f"{item_id}-side-right", "right_side", "右侧板", depth, body_height, ("left", "right")),
            )
        if structure == "busway":
            return (
                Part(f"{item_id}-side-left", "left_side", "左侧板", depth, height, ("top", "bottom")),
                Part(f"{item_id}-side-right", "right_side", "右侧板", depth, height, ("top", "bottom")),
                Part(f"{item_id}-cover-top", "top_cover", "上盖板", depth, width, ("left", "right")),
                Part(f"{item_id}-cover-bottom", "bottom_cover", "下盖板", depth, width, ("left", "right")),
                Part(f"{item_id}-end-left", "end_plate_left", "左端板", width, height, ("left", "right", "top", "bottom")),
                Part(f"{item_id}-end-right", "end_plate_right", "右端板", width, height, ("left", "right", "top", "bottom")),
            )
        raise DesignError(f"单件 {item_id} 的结构未知：{structure}")

    def _components(
        self,
        raw_components: Sequence[Mapping[str, Any]],
        item_id: str,
        structure: str,
        width: float,
        height: float,
        parts: tuple[Part, ...],
    ) -> tuple[Component, ...]:
        if structure == "busway" and raw_components:
            raise DesignError(f"母线槽 {item_id} 不安装柜内元件")
        if not raw_components:
            return ()

        catalog: list[Component] = []
        seen: set[str] = set()
        for raw in raw_components:
            kind = str(raw["kind"])
            if kind not in COMPONENT_SPEC:
                raise DesignError(f"单件 {item_id} 的元件种类未知：{kind}")
            if str(raw["id"]) in seen:
                raise DesignError(f"单件 {item_id} 的元件编号重复：{raw['id']}")
            seen.add(str(raw["id"]))
            quantity = int(raw["quantity"])
            if quantity < 1:
                raise DesignError(f"单件 {item_id} 的元件 {raw['id']} 数量必须为正")
            spec = COMPONENT_SPEC[kind]
            mounted_on = "door" if spec.get("door") and structure == "cabinet" else "plate"
            catalog.append(
                Component(
                    id=str(raw["id"]),
                    name=str(raw["name"]),
                    kind=kind,
                    quantity=quantity,
                    width=float(spec["width"]),
                    height=float(spec["height"]),
                    depth=float(spec["depth"]),
                    heat_w=float(spec["heat_w"]),
                    unit_price=float(spec["unit_price"]),
                    mounted_on=mounted_on,
                )
            )

        door = [component for component in catalog if component.mounted_on == "door"]
        plate = [component for component in catalog if component.mounted_on == "plate"]
        placed: list[Component] = []
        if door:
            placed.extend(self._place_door(door, item_id, width, height))
        if plate:
            surface = self._mount_surface(parts)
            placed.extend(self._place_grid(plate, item_id, surface))
        return tuple(placed)

    @staticmethod
    def _mount_surface(parts: tuple[Part, ...]) -> Part:
        for key in ("mounting_plate", "front_panel"):
            for part in parts:
                if part.key == key:
                    return part
        raise DesignError("结构里没有可用的安装面")

    @staticmethod
    def _place_door(components: Sequence[Component], item_id: str, width: float, height: float) -> list[Component]:
        placed: list[Component] = []
        y = DOOR_TOP
        for component in components:
            if y + component.height > height - 100.0 + 1e-9:
                raise DesignError(f"单件 {item_id} 的门装元件 {component.id} 超出前门高度")
            x = (width - component.width) / 2.0
            if x < DOOR_MARGIN - 1e-9:
                raise DesignError(f"单件 {item_id} 的门装元件 {component.id} 超出前门宽度")
            placed.append(replace(component, x=x, y=y))
            y += component.height + DOOR_GAP
        return placed

    @staticmethod
    def _place_grid(components: Sequence[Component], item_id: str, surface: Part) -> list[Component]:
        placed: list[Component] = []
        x = MOUNT_MARGIN
        y = MOUNT_TOP
        column_width = 0.0
        for component in components:
            if y + component.height > surface.width - MOUNT_TOP + 1e-9:
                x += column_width + COLUMN_GAP
                y = MOUNT_TOP
                column_width = 0.0
            if x + component.width > surface.length - MOUNT_MARGIN + 1e-9:
                raise DesignError(f"单件 {item_id} 的板装元件 {component.id} 超出安装板")
            placed.append(replace(component, x=x, y=y))
            column_width = max(column_width, component.width)
            y += component.height + ROW_GAP
        return placed

    def _holes(
        self,
        item_id: str,
        structure: str,
        width: float,
        height: float,
        parts: tuple[Part, ...],
        components: tuple[Component, ...],
    ) -> tuple[Hole, ...]:
        by_key = {part.key: part for part in parts}
        holes: list[Hole] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        for component in components:
            part = by_key["front_door"] if component.mounted_on == "door" else self._mount_surface(parts)
            inset = HOLE_INSET
            for dx, dy in (
                (component.x - inset, component.y - inset),
                (component.x + component.width + inset, component.y - inset),
                (component.x - inset, component.y + component.height + inset),
                (component.x + component.width + inset, component.y + component.height + inset),
            ):
                add(part, dx, dy, COMPONENT_HOLE_DIAMETER, "component")

        if structure == "cabinet":
            door = by_key["front_door"]
            add(door, 20.0, 200.0, HINGE_DIAMETER, "hinge")
            add(door, 20.0, height - 200.0, HINGE_DIAMETER, "hinge")
            back = by_key["back_panel"]
            add(back, 60.0, 60.0, GROUND_DIAMETER, "ground")
            add(back, width - 60.0, 60.0, GROUND_DIAMETER, "ground")
        elif structure == "console":
            back = by_key["back_panel"]
            add(back, 60.0, 60.0, GROUND_DIAMETER, "ground")
            add(back, width - 60.0, 60.0, GROUND_DIAMETER, "ground")
        else:
            end = by_key["end_plate_left"]
            add(end, 25.0, 25.0, GROUND_DIAMETER, "ground")
            add(end, width - 25.0, 25.0, GROUND_DIAMETER, "ground")
            for part in (by_key["end_plate_left"], by_key["end_plate_right"]):
                for x, y in ((25.0, height - 25.0), (width - 25.0, height - 25.0)):
                    add(part, x, y, BOLT_DIAMETER, "bolt")

        for hole in holes:
            part = next(part for part in parts if part.id == hole.part_id)
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出板件 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出板件 {part.key} 的纵向范围")
        return tuple(holes)

    @staticmethod
    def _busbar(raw: Mapping[str, Any] | None, item_id: str) -> Busbar:
        if raw is None:
            raise DesignError(f"单件 {item_id} 缺少铜排参数")
        busbar = Busbar(
            width=float(raw["width_mm"]),
            thickness=float(raw["thickness_mm"]),
            length=float(raw["length_mm"]),
            phases=int(raw["phases"]),
            current=float(raw["current_a"]),
        )
        if min(busbar.width, busbar.thickness, busbar.length, busbar.current) <= 0:
            raise DesignError(f"单件 {item_id} 的铜排尺寸与电流必须为正")
        if busbar.phases < 1:
            raise DesignError(f"单件 {item_id} 的铜排相数必须为正")
        return busbar

    @staticmethod
    def _cable(raw: Mapping[str, Any] | None, item_id: str) -> Cable:
        if raw is None:
            raise DesignError(f"单件 {item_id} 缺少线缆参数")
        cable = Cable(
            length_m=float(raw["length_m"]),
            section_mm2=float(raw["section_mm2"]),
            cores=int(raw["cores"]),
        )
        if cable.length_m < 0 or cable.section_mm2 <= 0:
            raise DesignError(f"单件 {item_id} 的线缆长度与截面不合法")
        if cable.cores < 2:
            raise DesignError(f"单件 {item_id} 的线缆芯数至少为 2")
        return cable
