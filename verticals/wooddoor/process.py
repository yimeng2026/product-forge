"""木门/定制门工艺引擎：设计 → 下料部件、封边、五金孔、玻璃、芯材与百叶。

一个单件只在这里展开一次。门套拆成两根立梃加一根上槛；其余品类是一块门板，
玻璃门与百叶门在门板上增加内轮廓，内轮廓长度同时计入切割与 CNC 镂铣。
"""

from __future__ import annotations

from typing import Any, Mapping

from .model import (
    CATEGORY_SPEC,
    EDGE_SIDES,
    Core,
    DesignError,
    Edge,
    Glass,
    Hole,
    Item,
    Louver,
    Material,
    Part,
    load_materials,
)

HINGE_CUP_DIAMETER = 35.0
HINGE_CUP_INSET = 22.5
LOCK_DIAMETER = 54.0
LOCK_INSET = 54.0
ROLLER_DIAMETER = 12.0
MOUNT_DIAMETER = 8.0


def _side_length(part: Part, side: str) -> float:
    return part.length if side in ("left", "right") else part.width


class WoodDoorProcessEngine:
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

        edge_band = float(raw["edge_band_mm"])
        if edge_band <= 0:
            raise DesignError(f"单件 {item_id} 的封边条厚度必须为正")
        edge_sides = tuple(str(side) for side in raw["edge_sides"])
        if not edge_sides:
            raise DesignError(f"单件 {item_id} 没有声明封边边")
        for side in edge_sides:
            if side not in EDGE_SIDES:
                raise DesignError(f"单件 {item_id} 的封边边向非法：{side}")
        if len(set(edge_sides)) != len(edge_sides):
            raise DesignError(f"单件 {item_id} 的封边边向重复")

        hinge_count = int(raw.get("hinge_count", 0))
        lock_count = int(raw.get("lock_count", 0))
        roller_count = int(raw.get("roller_count", 0))
        for label, value in (("铰链", hinge_count), ("锁具", lock_count), ("滑轮", roller_count)):
            if value < 0:
                raise DesignError(f"单件 {item_id} 的{label}数量不能为负")

        frame_width = float(raw.get("frame_width_mm", 0.0))
        if spec.get("multi_part"):
            if frame_width <= 0:
                raise DesignError(f"门套 {item_id} 必须给出 frame_width_mm")
            if frame_width >= min(width, height):
                raise DesignError(f"门套 {item_id} 的型材宽度不小于洞口尺寸")
        elif frame_width:
            raise DesignError(f"单件 {item_id} 不是门套，不能有 frame_width_mm")

        parts = self._parts(item_id, category, width, height, frame_width)
        edges = self._edges(parts, edge_sides)
        glass = self._glass(raw.get("glass"), item_id, category, width, height)
        core = self._core(raw.get("core"), item_id, category, material, width, height)
        louver = self._louver(raw.get("louver"), item_id, category, width, height)
        holes = self._holes(
            item_id=item_id,
            category=category,
            parts=parts,
            width=width,
            height=height,
            frame_width=frame_width,
            hinge_count=hinge_count,
            lock_count=lock_count,
            roller_count=roller_count,
            handle_height=float(raw.get("handle_height_mm", 1000.0)),
        )

        area = sum(part.area_m2 for part in parts)
        paint_area = 2.0 * area
        if glass is not None:
            paint_area -= 2.0 * glass.area_m2
        if louver is not None:
            paint_area -= 2.0 * louver.slat_count * louver.slot_length * louver.slot_width / 1_000_000.0
        if paint_area < -1e-9:
            raise DesignError(f"单件 {item_id} 的饰面面积不为正")

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            material=material,
            quantity=quantity,
            width=width,
            height=height,
            edge_band=edge_band,
            edge_sides=edge_sides,
            parts=parts,
            edges=edges,
            holes=holes,
            hinge_count=hinge_count,
            lock_count=lock_count,
            roller_count=roller_count,
            glass=glass,
            core=core,
            louver=louver,
            frame_width=frame_width,
            paint_area_m2=max(paint_area, 0.0),
        )

    def _parts(self, item_id: str, category: str, width: float, height: float, frame_width: float) -> tuple[Part, ...]:
        if CATEGORY_SPEC[category].get("multi_part"):
            return (
                Part(f"{item_id}-jamb_left", "jamb_left", "立梃", height, frame_width),
                Part(f"{item_id}-jamb_right", "jamb_right", "立梃", height, frame_width),
                Part(f"{item_id}-head", "head", "上槛", width, frame_width),
            )
        return (Part(f"{item_id}-panel", "panel", "门板", width, height),)

    @staticmethod
    def _edges(parts: tuple[Part, ...], edge_sides: tuple[str, ...]) -> tuple[Edge, ...]:
        return tuple(Edge(part.id, side, _side_length(part, side)) for part in parts for side in edge_sides)

    @staticmethod
    def _glass(raw: Mapping[str, Any] | None, item_id: str, category: str, width: float, height: float) -> Glass | None:
        if raw is None:
            if CATEGORY_SPEC[category].get("glass"):
                raise DesignError(f"玻璃门 {item_id} 缺少 glass 参数")
            return None
        if not CATEGORY_SPEC[category].get("glass"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许开玻璃洞")
        glass = Glass(float(raw["thickness_mm"]), float(raw["width_mm"]), float(raw["height_mm"]))
        if min(glass.thickness, glass.width, glass.height) <= 0:
            raise DesignError(f"玻璃门 {item_id} 的玻璃厚度与宽高必须为正")
        if glass.width >= width or glass.height >= height:
            raise DesignError(f"玻璃门 {item_id} 的玻璃开洞超出门板")
        return glass

    @staticmethod
    def _core(raw: Mapping[str, Any] | None, item_id: str, category: str, material: Material, width: float, height: float) -> Core | None:
        if raw is None:
            if CATEGORY_SPEC[category].get("core"):
                raise DesignError(f"防火门 {item_id} 缺少 core 参数")
            return None
        if not CATEGORY_SPEC[category].get("core"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许填芯材")
        core = Core(
            kind=str(raw["kind"]),
            thickness=float(raw["thickness_mm"]),
            density=float(raw["density_kg_m3"]),
            area_m2=max(width - 100.0, 0.0) * max(height - 200.0, 0.0) / 1_000_000.0,
        )
        if min(core.thickness, core.density) <= 0 or core.area_m2 <= 0:
            raise DesignError(f"防火门 {item_id} 的芯材参数必须为正")
        if core.thickness >= material.thickness:
            raise DesignError(f"防火门 {item_id} 的芯材厚度不得大于门扇板厚")
        return core

    @staticmethod
    def _louver(raw: Mapping[str, Any] | None, item_id: str, category: str, width: float, height: float) -> Louver | None:
        if raw is None:
            if CATEGORY_SPEC[category].get("louver"):
                raise DesignError(f"百叶门 {item_id} 缺少 louver 参数")
            return None
        if not CATEGORY_SPEC[category].get("louver"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许开百叶槽")
        louver = Louver(
            slat_count=int(raw["slat_count"]),
            slot_width=float(raw["slot_width_mm"]),
            slot_pitch=float(raw["slot_pitch_mm"]),
            slot_length=float(raw["slot_length_mm"]),
        )
        if louver.slat_count < 1:
            raise DesignError(f"百叶门 {item_id} 的叶片数必须为正")
        if min(louver.slot_width, louver.slot_pitch, louver.slot_length) <= 0:
            raise DesignError(f"百叶门 {item_id} 的槽尺寸必须为正")
        if louver.slot_length >= width:
            raise DesignError(f"百叶门 {item_id} 的槽长超出门板宽度")
        return louver

    def _holes(
        self,
        *,
        item_id: str,
        category: str,
        parts: tuple[Part, ...],
        width: float,
        height: float,
        frame_width: float,
        hinge_count: int,
        lock_count: int,
        roller_count: int,
        handle_height: float,
    ) -> tuple[Hole, ...]:
        holes: list[Hole] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        if CATEGORY_SPEC[category].get("multi_part"):
            for part in parts:
                if part.key in ("jamb_left", "jamb_right"):
                    for x in (200.0, height - 200.0):
                        add(part, x, frame_width / 2.0, MOUNT_DIAMETER, "mount")
                else:
                    for x in (200.0, width - 200.0):
                        add(part, x, frame_width / 2.0, MOUNT_DIAMETER, "mount")
        else:
            panel = parts[0]
            if hinge_count:
                edges = ("left", "right") if CATEGORY_SPEC[category].get("double_hinge") else ("left",)
                positions = _spread(hinge_count, 150.0, height - 150.0)
                for y in positions:
                    for side in edges:
                        x = HINGE_CUP_INSET if side == "left" else width - HINGE_CUP_INSET
                        add(panel, x, y, HINGE_CUP_DIAMETER, "hinge")
            if lock_count:
                y = min(max(handle_height, 300.0), height - 300.0)
                add(panel, width - LOCK_INSET, y, LOCK_DIAMETER, "lock")
            if roller_count:
                positions = [
                    (60.0, 40.0),
                    (width - 60.0, 40.0),
                    (60.0, height - 40.0),
                    (width - 60.0, height - 40.0),
                ]
                for index, (x, y) in enumerate(positions[: max(roller_count, 0)]):
                    add(panel, x, y, ROLLER_DIAMETER, f"roller{index + 1}")

        for hole in holes:
            part = next(part for part in parts if part.id == hole.part_id)
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的纵向范围")
        return tuple(holes)


def _spread(count: int, start: float, end: float) -> list[float]:
    if count <= 1:
        return [(start + end) / 2.0]
    step = (end - start) / (count - 1)
    return [start + index * step for index in range(count)]


def hole_positions(item: Item) -> list[tuple[str, float, float, float]]:
    """返回（五金类型, 孔心 x, 孔心 y, 孔径），供成本与示意图使用。"""
    return [(hole.kind, hole.x, hole.y, hole.diameter) for hole in item.holes]
