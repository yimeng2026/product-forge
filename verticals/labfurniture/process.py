"""实验室家具工艺引擎：设计 → 台面/柜体下料部件、水电孔、水槽、视窗与排风参数。

台面与柜体用不同材料，一块部件只属于一种材料。通风柜按排风量与视窗开口面积算面风速，
按风量反算管道直径；水槽在台面上开孔。所有尺寸只在这里算一次。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import (
    BODY_KINDS,
    CATEGORY_SPEC,
    EDGE_SIDES,
    WORKTOP_KINDS,
    Airflow,
    DesignError,
    Hole,
    Item,
    Material,
    Part,
    Sash,
    Sink,
    Utility,
    load_materials,
)

HINGE_CUP_DIAMETER = 35.0
HINGE_CUP_INSET = 22.5
SHELF_PIN_DIAMETER = 5.0
LEG_HOLE_DIAMETER = 8.0
BOLT_DIAMETER = 8.0
POST_HOLE_DIAMETER = 8.0
BACKSPLASH_HEIGHT = 50.0
BENCH_CLEARANCE = 30.0

MEDIUMS = ("acid", "alkali", "solvent", "heat", "none")
UTILITY_KINDS = ("water", "gas", "electric", "drain")


class LabFurnitureProcessEngine:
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

        worktop = self._material(raw.get("worktop"), materials, item_id, "台面材料")
        body = self._material(raw.get("body"), materials, item_id, "柜体材料")
        if spec.get("worktop") and worktop is None:
            raise DesignError(f"单件 {item_id} 必须给出台面材料")
        if not spec.get("worktop") and worktop is not None:
            raise DesignError(f"单件 {item_id} 的品类 {category} 没有台面")
        if body is None:
            raise DesignError(f"单件 {item_id} 必须给出柜体材料")
        if worktop is not None and worktop.kind not in WORKTOP_KINDS:
            raise DesignError(f"单件 {item_id} 的台面材料必须是台面类")
        if body.kind not in BODY_KINDS:
            raise DesignError(f"单件 {item_id} 的柜体材料必须是柜体类")

        medium = str(raw["medium"])
        if medium not in MEDIUMS:
            raise DesignError(f"单件 {item_id} 的介质类型未知：{medium}")
        load = float(raw["load_kg_m2"])
        if load < 0:
            raise DesignError(f"单件 {item_id} 的台面载荷不能为负")
        edge_band = float(raw["edge_band_mm"])
        if edge_band <= 0:
            raise DesignError(f"单件 {item_id} 的封边条厚度必须为正")
        edge_overhang = float(raw.get("edge_overhang_mm", 0.0))
        if edge_overhang < 0:
            raise DesignError(f"单件 {item_id} 的台面悬挑不能为负")

        shelf_layers = int(raw.get("shelf_layers", 0))
        shelf_load = float(raw.get("shelf_load_kg", 0.0))
        leveling_feet = int(raw.get("leveling_feet", 0))
        vibration_pad = bool(raw.get("vibration_pad", False))
        if shelf_layers < 0 or shelf_load < 0 or leveling_feet < 0:
            raise DesignError(f"单件 {item_id} 的层板与调整脚参数不能为负")

        sink = self._sink(raw.get("sink"), item_id, category, width, depth)
        airflow = self._airflow(raw.get("airflow"), item_id, category, width, height)
        sash = self._sash(raw.get("sash"), item_id, category, width, airflow)
        utilities = self._utilities(raw.get("utilities") or [], item_id, category, width, depth)

        parts = self._parts(item_id, category, structure, width, height, depth, worktop, body, shelf_layers, airflow)
        holes = self._holes(item_id, structure, parts, utilities, depth, height)

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            structure=structure,
            quantity=quantity,
            width=width,
            height=height,
            depth=depth,
            worktop=worktop,
            body=body,
            medium=medium,
            load_kg_m2=load,
            edge_band=edge_band,
            edge_overhang=edge_overhang,
            shelf_layers=shelf_layers,
            shelf_load_kg=shelf_load,
            leveling_feet=leveling_feet,
            vibration_pad=vibration_pad,
            parts=parts,
            holes=holes,
            utilities=utilities,
            sink=sink,
            sash=sash,
            airflow=airflow,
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
    def _sink(raw: Mapping[str, Any] | None, item_id: str, category: str, width: float, depth: float) -> Sink | None:
        if raw is None:
            if CATEGORY_SPEC[category].get("sink"):
                raise DesignError(f"洗涤台 {item_id} 缺少水槽参数")
            return None
        if not CATEGORY_SPEC[category].get("sink"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许水槽")
        sink = Sink(float(raw["width_mm"]), float(raw["height_mm"]), float(raw["depth_mm"]))
        if min(sink.width, sink.height, sink.depth) <= 0:
            raise DesignError(f"洗涤台 {item_id} 的水槽尺寸必须为正")
        if sink.width >= width or sink.height >= depth:
            raise DesignError(f"洗涤台 {item_id} 的水槽超出 台面")
        return sink

    @staticmethod
    def _airflow(raw: Mapping[str, Any] | None, item_id: str, category: str, width: float, height: float) -> Airflow | None:
        if raw is None:
            if CATEGORY_SPEC[category].get("airflow"):
                raise DesignError(f"单件 {item_id} 缺少排风参数")
            return None
        if not CATEGORY_SPEC[category].get("airflow"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许排风参数")
        airflow = Airflow(
            airflow_m3h=float(raw["airflow_m3h"]),
            opening_width=float(raw["opening_width_mm"]),
            opening_height=float(raw["opening_height_mm"]),
            duct_diameter=float(raw["duct_diameter_mm"]),
            fan_count=int(raw["fan_count"]),
            duct_length_m=float(raw["duct_length_m"]),
        )
        if min(airflow.airflow_m3h, airflow.opening_width, airflow.opening_height, airflow.duct_diameter) <= 0:
            raise DesignError(f"单件 {item_id} 的排风量与开口、管径必须为正")
        if airflow.fan_count < 1:
            raise DesignError(f"单件 {item_id} 的风机数量至少为 1")
        if airflow.duct_length_m < 0:
            raise DesignError(f"单件 {item_id} 的管道长度不能为负")
        if airflow.opening_width > width + 1e-9 or airflow.opening_height > height + 1e-9:
            raise DesignError(f"单件 {item_id} 的开口尺寸超出设备外形")
        return airflow

    @staticmethod
    def _sash(raw: Mapping[str, Any] | None, item_id: str, category: str, width: float, airflow: Airflow | None) -> Sash | None:
        if raw is None:
            if CATEGORY_SPEC[category].get("sash"):
                raise DesignError(f"通风柜 {item_id} 缺少视窗参数")
            return None
        if not CATEGORY_SPEC[category].get("sash"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 不允许视窗")
        sash = Sash(float(raw["width_mm"]), float(raw["height_mm"]), float(raw["thickness_mm"]))
        if min(sash.width, sash.height, sash.thickness) <= 0:
            raise DesignError(f"通风柜 {item_id} 的视窗尺寸必须为正")
        if sash.width > width + 1e-9:
            raise DesignError(f"通风柜 {item_id} 的视窗超出台面宽度")
        if airflow is not None and sash.width + 1e-9 < airflow.opening_width:
            raise DesignError(f"通风柜 {item_id} 的视窗窄于开口")
        return sash

    @staticmethod
    def _utilities(raw: Sequence[Mapping[str, Any]], item_id: str, category: str, width: float, depth: float) -> tuple[Utility, ...]:
        if raw and not CATEGORY_SPEC[category].get("worktop"):
            raise DesignError(f"单件 {item_id} 的品类 {category} 没有台面，不能开水电孔")
        utilities: list[Utility] = []
        for row in raw:
            kind = str(row["kind"])
            if kind not in UTILITY_KINDS:
                raise DesignError(f"单件 {item_id} 的水电孔类型未知：{kind}")
            utility = Utility(kind, float(row["x_mm"]), float(row["y_mm"]), float(row["diameter_mm"]))
            if utility.diameter <= 0 or utility.x < 0 or utility.y < 0:
                raise DesignError(f"单件 {item_id} 的水电孔参数不合法")
            if utility.x + utility.diameter / 2 > width + 1e-9 or utility.y + utility.diameter / 2 > depth + 1e-9:
                raise DesignError(f"单件 {item_id} 的水电孔超出台面")
            utilities.append(utility)
        return tuple(utilities)

    def _parts(
        self,
        item_id: str,
        category: str,
        structure: str,
        width: float,
        height: float,
        depth: float,
        worktop: Material | None,
        body: Material | None,
        shelf_layers: int,
        airflow: Airflow | None,
    ) -> tuple[Part, ...]:
        assert body is not None
        body_id = body.id
        parts: list[Part] = []
        if structure == "bench":
            assert worktop is not None
            leg_height = height - BENCH_CLEARANCE
            if leg_height <= 0:
                raise DesignError(f"单件 {item_id} 的台体高度不为正")
            parts.append(Part(f"{item_id}-top", "worktop", "台面", width, depth, worktop.id))
            parts.append(Part(f"{item_id}-splash", "backsplash", "后挡水", width, BACKSPLASH_HEIGHT, worktop.id))
            parts.append(Part(f"{item_id}-left", "left_side", "侧板", depth, leg_height, body_id, ("right",)))
            parts.append(Part(f"{item_id}-right", "right_side", "侧板", depth, leg_height, body_id, ("left",)))
            if CATEGORY_SPEC[category].get("shelf"):
                shelf_width = width - 40.0
                shelf_depth = depth - 60.0
                if min(shelf_width, shelf_depth) <= 0:
                    raise DesignError(f"单件 {item_id} 的层板尺寸不为正")
                parts.append(Part(f"{item_id}-shelf", "shelf", "层板", shelf_width, shelf_depth, body_id, EDGE_SIDES))
        elif structure == "cabinet":
            parts.append(Part(f"{item_id}-top", "top_plate", "顶板", width, depth, body_id, EDGE_SIDES))
            parts.append(Part(f"{item_id}-bottom", "bottom_plate", "底板", width, depth, body_id, EDGE_SIDES))
            parts.append(Part(f"{item_id}-left", "left_side", "侧板", depth, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-right", "right_side", "侧板", depth, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-back", "back_panel", "背板", width, height, body_id, ("left", "right")))
            door_width = width / 2.0 - 3.0
            if door_width <= 0:
                raise DesignError(f"单件 {item_id} 的门宽不为正")
            parts.append(Part(f"{item_id}-door-left", "door_left", "门板", door_width, height - 10.0, body_id, EDGE_SIDES))
            parts.append(Part(f"{item_id}-door-right", "door_right", "门板", door_width, height - 10.0, body_id, EDGE_SIDES))
            parts.append(Part(f"{item_id}-shelf", "shelf", "层板", width - 40.0, depth - 30.0, body_id, EDGE_SIDES))
        elif structure == "hood":
            assert worktop is not None
            parts.append(Part(f"{item_id}-top", "worktop", "台面", width, depth, worktop.id))
            parts.append(Part(f"{item_id}-roof", "top_plate", "顶板", width, depth, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-left", "left_side", "侧板", depth, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-right", "right_side", "侧板", depth, height, body_id, ("left", "right")))
            half_back = width / 2.0
            parts.append(Part(f"{item_id}-back-left", "back_panel_left", "背板", half_back, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-back-right", "back_panel_right", "背板", half_back, height, body_id, ("left", "right")))
            baffle_width = (width - 60.0) / 2.0
            baffle_height = height - 180.0
            if min(baffle_width, baffle_height) <= 0:
                raise DesignError(f"单件 {item_id} 的导流板尺寸不为正")
            parts.append(Part(f"{item_id}-baffle-left", "baffle_left", "导流板", baffle_width, baffle_height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-baffle-right", "baffle_right", "导流板", baffle_width, baffle_height, body_id, ("left", "right")))
        elif structure == "shelf":
            if shelf_layers < 1:
                raise DesignError(f"试剂架 {item_id} 至少要有 1 层层板")
            parts.append(Part(f"{item_id}-post-left", "post_left", "立柱", height, 40.0, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-post-right", "post_right", "立柱", height, 40.0, body_id, ("left", "right")))
            for index in range(1, shelf_layers + 1):
                parts.append(Part(f"{item_id}-layer-{index}", f"layer_{index}", "层板", width, depth, body_id, EDGE_SIDES))
        elif structure == "exhaust":
            if airflow is None:
                raise DesignError(f"排风罩 {item_id} 缺少排风参数")
            parts.append(Part(f"{item_id}-front", "front_panel", "前板", width, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-back", "back_panel", "后板", width, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-left", "left_side", "侧板", depth, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-right", "right_side", "侧板", depth, height, body_id, ("left", "right")))
            parts.append(Part(f"{item_id}-roof", "top_plate", "顶板", width, depth, body_id, EDGE_SIDES))
            flange = airflow.duct_diameter
            parts.append(Part(f"{item_id}-flange", "flange", "接管法兰", flange, flange, body_id))
        else:
            raise DesignError(f"单件 {item_id} 的结构未知：{structure}")
        return tuple(parts)

    def _holes(
        self,
        item_id: str,
        structure: str,
        parts: tuple[Part, ...],
        utilities: tuple[Utility, ...],
        depth: float,
        height: float,
    ) -> tuple[Hole, ...]:
        by_key = {part.key: part for part in parts}
        holes: list[Hole] = []

        def add(part: Part, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part.id, x, y, diameter, kind))

        worktop = by_key.get("worktop")
        if worktop is not None:
            for utility in utilities:
                add(worktop, utility.x, utility.y, utility.diameter, utility.kind)

        if structure == "bench":
            leg_height = height - BENCH_CLEARANCE
            for key in ("left_side", "right_side"):
                part = by_key[key]
                for x, y in ((30.0, 30.0), (depth - 30.0, 30.0), (30.0, leg_height - 30.0), (depth - 30.0, leg_height - 30.0)):
                    add(part, x, y, LEG_HOLE_DIAMETER, "leg")
        elif structure == "cabinet":
            for key in ("door_left", "door_right"):
                part = by_key[key]
                add(part, HINGE_CUP_INSET, 100.0, HINGE_CUP_DIAMETER, "hinge")
                add(part, HINGE_CUP_INSET, part.width - 100.0, HINGE_CUP_DIAMETER, "hinge")
            for key in ("left_side", "right_side"):
                part = by_key[key]
                for y in (300.0, 600.0, 900.0, 1200.0):
                    if y + SHELF_PIN_DIAMETER / 2 < part.width - 20.0:
                        add(part, 37.0, y, SHELF_PIN_DIAMETER, "shelf_pin")
        elif structure == "shelf":
            for key in ("post_left", "post_right"):
                part = by_key[key]
                add(part, 100.0, 20.0, POST_HOLE_DIAMETER, "post")
                add(part, part.length - 100.0, 20.0, POST_HOLE_DIAMETER, "post")
        elif structure == "exhaust":
            flange = by_key["flange"]
            size = flange.length
            for x, y in ((20.0, 20.0), (size - 20.0, 20.0), (20.0, size - 20.0), (size - 20.0, size - 20.0)):
                add(flange, x, y, BOLT_DIAMETER, "bolt")

        for hole in holes:
            part = next(part for part in parts if part.id == hole.part_id)
            if hole.x - hole.radius < -1e-9 or hole.x + hole.radius > part.length + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的横向范围")
            if hole.y - hole.radius < -1e-9 or hole.y + hole.radius > part.width + 1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出部件 {part.key} 的纵向范围")
        return tuple(holes)
