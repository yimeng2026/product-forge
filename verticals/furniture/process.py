"""家具工艺引擎：板件分解、开孔与封边。

单一几何真相：板件的下料尺寸只在这里计算一次，cutlist、排版、用料、报价和报告
都从同一份 Panel 派生，后续阶段不再各自推算尺寸。

构造约定（板式柜，32mm 系统）：
- 柜体坐标：x 向右，y 由前向后，z 向上；柜体落地高度为 z。
- 侧板整高落地，顶/底板夹在两块侧板之间；背板开槽嵌入。
- 门为全盖门，成品尺寸由柜体尺寸和门缝决定，下料尺寸再扣除四边封边厚度。
- 抽屉为内抽屉：面板夹在侧板之间，盒体两侧各留滑轨安装间隙。
- 板件坐标：u 沿 length，v 沿 width。侧板 u=z、v=y（v=0 为前边）；
  顶/底/层板 u=x、v=y；背板 u=z、v=x；门与抽屉面板按纹理方向取 u=z（竖纹）或 u=x（横纹）。
- 孔位坐标 (u, v) 所在的面记在 Panel.hole_view 里：正面视图或背面视图。
"""

from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Protocol, TypeVar

from .model import EdgeBand, Hardware, Hole, Material, Panel, mm

T = TypeVar("T", bound="_Identified")


class _Identified(Protocol):
    id: str


class DesignError(ValueError):
    """设计无法被分解（引用缺失、尺寸矛盾等）。"""


# 铰链数量随门高（成品高度）递增
HINGE_TABLE: tuple[tuple[float, int], ...] = ((1000.0, 2), (1600.0, 3), (2000.0, 4), (2400.0, 5))
HINGE_FALLBACK = 6
HINGE_END_OFFSET = 100.0  # 首末铰链距门上下边
HINGE_CUP_DIAMETER = 35.0
HINGE_CUP_EDGE = 22.5  # 杯孔中心到门边（成品）
HINGE_CUP_DEPTH = 12.5

SYSTEM32_FRONT = 37.0  # 系统 32：前排孔距板件前边
SYSTEM32_PITCH = 32.0
PIN_DIAMETER = 5.0
PIN_DEPTH = 8.0
PLATE_DEPTH = 11.0

HANDLE_EDGE = 40.0
HANDLE_DIAMETER = 5.0
HANDLE_HEIGHT = 1000.0

DOOR_GAP = 2.0
DRAWER_GAP = 2.0
SLIDE_CLEARANCE = 13.0  # 抽屉盒每侧留给滑轨的安装间隙
DRAWER_GROOVE = 6.0  # 抽屉底板嵌槽深度
DRAWER_LIFT = 10.0  # 抽屉盒底面相对面板下沿的抬高
SHELF_ZONE_CLEARANCE = 20.0  # 层板区与抽屉之间的净空


def hinge_count_for(door_height: float) -> int:
    for limit, count in HINGE_TABLE:
        if door_height <= limit:
            return count
    return HINGE_FALLBACK


_X_AXIS = (1, 0, 0)
_Y_AXIS = (0, 1, 0)
_Z_AXIS = (0, 0, 1)
_FRONT_NORMAL = (0, -1, 0)  # 柜体朝外的方向


def hole_view_of(
    u_axis: tuple[int, int, int], v_axis: tuple[int, int, int], front_normal: tuple[int, int, int]
) -> str:
    """孔位坐标 (u, v) 是从板件哪一面看的。

    (u × v) 与板件正面法向同向时，(u, v) 是正面视图；反向则是背面视图。
    """
    cross = (
        u_axis[1] * v_axis[2] - u_axis[2] * v_axis[1],
        u_axis[2] * v_axis[0] - u_axis[0] * v_axis[2],
        u_axis[0] * v_axis[1] - u_axis[1] * v_axis[0],
    )
    return "front" if sum(a * b for a, b in zip(cross, front_normal)) > 0 else "back"


def _front_hole_view(vertical: bool) -> str:
    """门与抽屉面板：竖纹时 u=z、v=x，横纹时 u=x、v=z；坐标都按正面视图取。"""
    return hole_view_of(_Z_AXIS, _X_AXIS, _FRONT_NORMAL) if vertical else hole_view_of(_X_AXIS, _Z_AXIS, _FRONT_NORMAL)


def _index(items: Iterable[Mapping[str, Any]], factory: Callable[[Mapping[str, Any]], T], label: str) -> dict[str, T]:
    result: dict[str, T] = {}
    for item in items:
        obj = factory(item)
        if obj.id in result:
            raise DesignError(f"{label} id 重复：{obj.id}")
        result[obj.id] = obj
    return result


class FurnitureProcessEngine:
    """把设计分解为可制造板件。实现 core.geometry.ProcessEngine。"""

    def process(self, design: Mapping[str, Any], params: Mapping[str, Any]) -> list[Panel]:
        self._materials = _index(design["materials"], Material.from_dict, "板材")
        self._hardware = _index(design["hardware"], Hardware.from_dict, "五金")
        self._bands = _index(design["edge_banding"]["bands"], EdgeBand.from_dict, "封边")
        self._by_role: dict[str, Hardware] = {}
        for item in self._hardware.values():
            if item.role in self._by_role:
                raise DesignError(f"五金用途 {item.role!r} 重复：{self._by_role[item.role].id} 与 {item.id}")
            self._by_role[item.role] = item
        self._band_defaults: Mapping[str, Any] = design["edge_banding"].get("defaults", {})
        self._door_grain: str = design["grain"]["default_door"]
        self._carcass_grain: str = design["grain"]["default_carcass"]

        panels: list[Panel] = []
        seen: set[str] = set()
        for cabinet in design["cabinets"]:
            if cabinet["id"] in seen:
                raise DesignError(f"柜体 id 重复：{cabinet['id']}")
            seen.add(cabinet["id"])
            panels.extend(self._cabinet(cabinet))
        return panels

    # ---- 引用 -------------------------------------------------------------

    def _material(self, material_id: str) -> Material:
        if material_id not in self._materials:
            raise DesignError(f"未定义的板材 {material_id!r}")
        return self._materials[material_id]

    def _hardware_item(self, hardware_id: str) -> Hardware:
        if hardware_id not in self._hardware:
            raise DesignError(f"未定义的五金 {hardware_id!r}")
        return self._hardware[hardware_id]

    def _band_thickness(self, band_id: str | None) -> float:
        if band_id is None:
            return 0.0
        if band_id not in self._bands:
            raise DesignError(f"未定义的封边 {band_id!r}")
        return self._bands[band_id].thickness

    # ---- 柜体 -------------------------------------------------------------

    def _cabinet(self, cabinet: Mapping[str, Any]) -> list[Panel]:
        cid = cabinet["id"]
        width = float(cabinet["width"])
        depth = float(cabinet["depth"])
        height = float(cabinet["height"])
        material = self._material(cabinet["material"])
        back_material = self._material(cabinet["back_material"])
        t = material.thickness

        carcass = cabinet.get("carcass", {})
        plinth = float(carcass.get("plinth_height", 0.0))
        groove = float(carcass.get("back_groove_depth", 8.0))
        setback = float(carcass.get("back_setback", 16.0))
        shelf_count = int(carcass.get("shelf_count", 0))
        shelf_setback = float(carcass.get("shelf_setback_front", 20.0))
        shelf_gap = float(carcass.get("shelf_side_gap", 1.0))
        exposed_top = bool(carcass.get("exposed_top", False))

        front_band = self._band_defaults.get("carcass_front")
        shelf_band = self._band_defaults.get("shelf_front")
        front_bt = self._band_thickness(front_band)
        shelf_bt = self._band_thickness(shelf_band)
        carcass_aligned = material.grain and self._carcass_grain == "length"

        inner_width = width - 2 * t
        inner_height = height - plinth - 2 * t
        inner_depth = depth - front_bt - setback - back_material.thickness
        if inner_width <= 0 or inner_height <= 0 or inner_depth <= 0:
            raise DesignError(f"{cid}：柜体尺寸不足以容纳板厚、背板与踢脚")
        if not 0 < groove < t:
            raise DesignError(f"{cid}：背板槽深 {groove:g} 必须大于 0 且小于板厚 {t:g}")
        if setback <= 0:
            raise DesignError(f"{cid}：背板后缩量必须大于 0")

        # 门
        doors = list(cabinet.get("doors", []))
        if len(doors) > 2:
            raise DesignError(f"{cid}：每个柜体最多 2 扇平开门（铰链只能落在侧板上）")
        door_panels: list[Panel] = []
        hinge_z: dict[str, list[float]] = {"left": [], "right": []}
        if doors:
            door_width_f = (width - (len(doors) + 1) * DOOR_GAP) / len(doors)
            door_height_f = height - 2 * DOOR_GAP
            for index, door in enumerate(doors):
                panel, side, positions = self._door(cid, cabinet, door, index, door_width_f, door_height_f)
                door_panels.append(panel)
                hinge_z[side].extend(positions)

        # 抽屉（自下而上排在底板之上）
        drawer_panels: list[Panel] = []
        slide_hole_z: list[float] = []
        z_cursor = plinth + t + DRAWER_GAP
        drawers = list(cabinet.get("drawers", []))
        for drawer in drawers:
            built, hole_z = self._drawer(cid, cabinet, drawer, z_cursor, inner_width, inner_depth, back_material)
            drawer_panels.extend(built)
            slide_hole_z.extend(hole_z)
            z_cursor += float(drawer["front_height"]) + DRAWER_GAP
        if drawers and z_cursor > height - t:
            raise DesignError(f"{cid}：抽屉总高超过柜体内高")

        # 层板：均布在抽屉上方（无抽屉时为整个内高）
        zone_bottom = z_cursor + SHELF_ZONE_CLEARANCE if drawers else plinth + t
        zone = height - t - zone_bottom
        if shelf_count and zone <= 0:
            raise DesignError(f"{cid}：抽屉上方没有空间放层板")
        shelf_z = [zone_bottom + zone * i / (shelf_count + 1) for i in range(1, shelf_count + 1)]

        side_width = depth - front_bt
        panels = [
            self._side(cid, "left", material, height, side_width, front_band, exposed_top, carcass_aligned, shelf_z, hinge_z["left"], slide_hole_z),
            self._side(cid, "right", material, height, side_width, front_band, exposed_top, carcass_aligned, shelf_z, hinge_z["right"], slide_hole_z),
            self._panel(f"{cid}.top", cid, "top", "顶板", material, inner_width, side_width, 1, carcass_aligned, {"L1": front_band} if front_band else {}),
            self._panel(f"{cid}.bottom", cid, "bottom", "底板", material, inner_width, side_width, 1, carcass_aligned, {"L1": front_band} if front_band else {}),
            self._panel(
                f"{cid}.back", cid, "back", "背板", back_material,
                inner_height + 2 * groove, inner_width + 2 * groove, 1,
                back_material.grain and self._carcass_grain == "length", {},
            ),
        ]
        if shelf_count:
            panels.append(
                self._panel(
                    f"{cid}.shelf", cid, "shelf", "层板", material,
                    inner_width - 2 * shelf_gap, inner_depth - shelf_setback - shelf_bt, shelf_count,
                    carcass_aligned, {"L1": shelf_band} if shelf_band else {},
                )
            )
        if plinth > 0:
            panels.append(self._panel(f"{cid}.plinth", cid, "plinth", "踢脚板", material, inner_width, plinth, 1, carcass_aligned, {}))
        panels.extend(door_panels)
        panels.extend(drawer_panels)
        return panels

    def _panel(
        self,
        panel_id: str,
        cabinet_id: str,
        role: str,
        name: str,
        material: Material,
        length: float,
        width: float,
        qty: int,
        grain_aligned: bool,
        bands: Mapping[str, str],
    ) -> Panel:
        if length <= 0 or width <= 0:
            raise DesignError(f"{panel_id}：下料尺寸必须为正（{length:g} × {width:g}）")
        return Panel(
            id=panel_id,
            cabinet_id=cabinet_id,
            role=role,
            name=name,
            material_id=material.id,
            thickness=material.thickness,
            length=mm(length),
            width=mm(width),
            qty=qty,
            grain_aligned=grain_aligned,
            bands=dict(bands),
            holes=(),
        )

    def _side(
        self,
        cid: str,
        side: str,
        material: Material,
        height: float,
        side_width: float,
        front_band: str | None,
        exposed_top: bool,
        grain_aligned: bool,
        shelf_z: list[float],
        hinge_z: list[float],
        slide_hole_z: list[float],
    ) -> Panel:
        """侧板：u=z（自下而上），v=y（v=0 为前边）。孔全部开在朝内面。"""
        t = material.thickness
        holes: list[Hole] = []
        for k, center in enumerate(shelf_z, 1):
            base = center - t / 2 - PIN_DIAMETER / 2  # 层板落在销上，销孔在层板底面下方半个孔径
            for row, v in (("f", SYSTEM32_FRONT), ("r", side_width - SYSTEM32_FRONT)):
                for j, dz in enumerate((-SYSTEM32_PITCH, 0.0, SYSTEM32_PITCH), 1):
                    holes.append(
                        Hole(
                            id=f"{cid}.{side}.pin{k}{row}{j}",
                            purpose="shelf_pin",
                            face="back",
                            u=mm(base + dz),
                            v=mm(v),
                            diameter=PIN_DIAMETER,
                            depth=PIN_DEPTH,
                            through=False,
                        )
                    )
        for k, z in enumerate(hinge_z, 1):
            for j, dz in enumerate((-SYSTEM32_PITCH / 2, SYSTEM32_PITCH / 2), 1):
                holes.append(
                    Hole(
                        id=f"{cid}.{side}.plate{k}{j}",
                        purpose="hinge_plate",
                        face="back",
                        u=mm(z + dz),
                        v=mm(SYSTEM32_FRONT),
                        diameter=PIN_DIAMETER,
                        depth=PLATE_DEPTH,
                        through=False,
                    )
                )
        for k, z in enumerate(slide_hole_z, 1):
            holes.append(
                Hole(
                    id=f"{cid}.{side}.slide{k}",
                    purpose="slide",
                    face="back",
                    u=mm(z),
                    v=mm(SYSTEM32_FRONT),
                    diameter=PIN_DIAMETER,
                    depth=PLATE_DEPTH,
                    through=False,
                )
            )
        bands = {}
        if front_band:
            bands["L1"] = front_band  # 前边
            if exposed_top:
                bands["W2"] = front_band  # 顶边外露时一并封边
        return Panel(
            id=f"{cid}.side.{side}",
            cabinet_id=cid,
            role="side",
            name="左侧板" if side == "left" else "右侧板",
            material_id=material.id,
            thickness=t,
            length=mm(height),
            width=mm(side_width),
            qty=1,
            grain_aligned=grain_aligned,
            bands=bands,
            holes=tuple(holes),
            hole_view=hole_view_of(_Z_AXIS, _Y_AXIS, (-1, 0, 0) if side == "left" else (1, 0, 0)),
        )

    # ---- 门 ---------------------------------------------------------------

    def _door(
        self,
        cid: str,
        cabinet: Mapping[str, Any],
        door: Mapping[str, Any],
        index: int,
        width_f: float,
        height_f: float,
    ) -> tuple[Panel, str, list[float]]:
        """返回（门板, 铰链所在侧, 各铰链的 z 坐标）。"""
        door_id = door["id"]
        hinge_side = door.get("hinge", "left" if index == 0 else "right")
        material = self._material(door.get("material", cabinet["material"]))
        band_id = door.get("band", self._band_defaults.get("door"))
        band_t = self._band_thickness(band_id)
        cut_w = width_f - 2 * band_t
        cut_h = height_f - 2 * band_t
        if cut_w <= 0 or cut_h <= 0:
            raise DesignError(f"{cid} 门 {door_id}：成品尺寸 {width_f:g} × {height_f:g} 不足以封边")

        grain = door.get("grain", self._door_grain)
        aligned = material.grain and grain != "none"
        vertical = grain != "horizontal"  # 竖纹：length 沿 z
        if not aligned and cut_w > cut_h:
            vertical = False  # 无纹理要求：长边记为 length

        count = int(door.get("hinge_count", hinge_count_for(height_f)))
        if count < 2:
            raise DesignError(f"{cid} 门 {door_id}：每扇门至少需要 2 只铰链")
        if height_f <= 2 * HINGE_END_OFFSET:
            raise DesignError(f"{cid} 门 {door_id}：门高 {height_f:g} 不足以布置铰链")
        step = (height_f - 2 * HINGE_END_OFFSET) / (count - 1)
        hinge_b = [HINGE_END_OFFSET + k * step for k in range(count)]

        def local(a: float, b: float) -> tuple[float, float]:
            """成品门坐标（a 沿 x，b 沿 z）→ 下料板件坐标（u, v）。"""
            return (b - band_t, a - band_t) if vertical else (a - band_t, b - band_t)

        cup_a = HINGE_CUP_EDGE if hinge_side == "left" else width_f - HINGE_CUP_EDGE
        cup_depth = min(HINGE_CUP_DEPTH, material.thickness - 3.0)
        holes: list[Hole] = []
        for k, b in enumerate(hinge_b, 1):
            u, v = local(cup_a, b)
            holes.append(
                Hole(
                    id=f"{door_id}.cup{k}",
                    purpose="hinge_cup",
                    face="back",
                    u=mm(u),
                    v=mm(v),
                    diameter=HINGE_CUP_DIAMETER,
                    depth=mm(cup_depth),
                    through=False,
                )
            )
        handle = self._by_role.get("handle")
        if handle is not None and handle.hole_spacing:
            handle_a = width_f - HANDLE_EDGE if hinge_side == "left" else HANDLE_EDGE
            handle_b = height_f / 2
            if height_f >= 1200:
                handle_b = min(max(HANDLE_HEIGHT - DOOR_GAP, 60.0), height_f - 60.0)
            for k, delta in enumerate((-handle.hole_spacing / 2, handle.hole_spacing / 2), 1):
                u, v = local(handle_a, handle_b + delta)
                holes.append(
                    Hole(
                        id=f"{door_id}.handle{k}",
                        purpose="handle",
                        face="front",
                        u=mm(u),
                        v=mm(v),
                        diameter=HANDLE_DIAMETER,
                        depth=material.thickness,
                        through=True,
                    )
                )

        length, width = (cut_h, cut_w) if vertical else (cut_w, cut_h)
        panel = Panel(
            id=f"{cid}.door.{door_id}",
            cabinet_id=cid,
            role="door",
            name=f"门板 {door_id}",
            material_id=material.id,
            thickness=material.thickness,
            length=mm(length),
            width=mm(width),
            qty=1,
            grain_aligned=aligned,
            bands={edge: band_id for edge in ("L1", "L2", "W1", "W2")} if band_id else {},
            holes=tuple(holes),
            hole_view=_front_hole_view(vertical),
        )
        return panel, hinge_side, [DOOR_GAP + b for b in hinge_b]

    # ---- 抽屉 -------------------------------------------------------------

    def _drawer(
        self,
        cid: str,
        cabinet: Mapping[str, Any],
        drawer: Mapping[str, Any],
        z0: float,
        inner_width: float,
        inner_depth: float,
        back_material: Material,
    ) -> tuple[list[Panel], list[float]]:
        """返回（抽屉板件, 侧板上滑轨孔的 z 坐标）。z0 为抽屉面板下沿。"""
        did = drawer["id"]
        front_height = float(drawer["front_height"])
        box_height = float(drawer["box_height"])
        box_depth = float(drawer["box_depth"])
        slide = self._hardware_item(drawer["slide"])
        if slide.role != "slide":
            raise DesignError(f"{cid} 抽屉 {did}：{slide.id} 不是滑轨")
        front_material = self._material(drawer.get("front_material", cabinet["material"]))
        box_material = self._material(drawer.get("box_material", cabinet["material"]))
        band_id = drawer.get("front_band", self._band_defaults.get("door"))
        band_t = self._band_thickness(band_id)

        front_width_f = inner_width - 2 * DRAWER_GAP
        cut_w = front_width_f - 2 * band_t
        cut_h = front_height - 2 * band_t
        if cut_w <= 0 or cut_h <= 0:
            raise DesignError(f"{cid} 抽屉 {did}：面板尺寸不足以封边")
        if box_height + DRAWER_LIFT > front_height:
            raise DesignError(f"{cid} 抽屉 {did}：盒高 {box_height:g} 超过面板可遮挡的高度")
        if box_depth > inner_depth:
            raise DesignError(f"{cid} 抽屉 {did}：盒深 {box_depth:g} 超过柜体内深 {inner_depth:g}")

        grain = drawer.get("grain", self._door_grain)
        aligned = front_material.grain and grain != "none"
        vertical = grain != "horizontal"
        if not aligned and cut_w > cut_h:
            vertical = False

        def local(a: float, b: float) -> tuple[float, float]:
            return (b - band_t, a - band_t) if vertical else (a - band_t, b - band_t)

        holes: list[Hole] = []
        handle = self._by_role.get("handle")
        if handle is not None and handle.hole_spacing:
            for k, delta in enumerate((-handle.hole_spacing / 2, handle.hole_spacing / 2), 1):
                u, v = local(front_width_f / 2 + delta, front_height / 2)
                holes.append(
                    Hole(
                        id=f"{did}.handle{k}",
                        purpose="handle",
                        face="front",
                        u=mm(u),
                        v=mm(v),
                        diameter=HANDLE_DIAMETER,
                        depth=front_material.thickness,
                        through=True,
                    )
                )

        t = box_material.thickness
        box_outer_width = inner_width - 2 * SLIDE_CLEARANCE
        if box_outer_width - 2 * t <= 0:
            raise DesignError(f"{cid} 抽屉 {did}：柜体宽度不足以安装抽屉盒")
        box_band = self._band_defaults.get("drawer_box_top")
        box_aligned = box_material.grain and self._carcass_grain == "length"
        length, width = (cut_h, cut_w) if vertical else (cut_w, cut_h)
        panels = [
            Panel(
                id=f"{cid}.drawer.{did}.front",
                cabinet_id=cid,
                role="drawer_front",
                name=f"抽屉面板 {did}",
                material_id=front_material.id,
                thickness=front_material.thickness,
                length=mm(length),
                width=mm(width),
                qty=1,
                grain_aligned=aligned,
                bands={edge: band_id for edge in ("L1", "L2", "W1", "W2")} if band_id else {},
                holes=tuple(holes),
                hole_view=_front_hole_view(vertical),
            ),
            self._panel(
                f"{cid}.drawer.{did}.box_side", cid, "drawer_side", f"抽屉盒侧板 {did}", box_material,
                box_depth, box_height, 2, box_aligned, {"L1": box_band} if box_band else {},
            ),
            self._panel(
                f"{cid}.drawer.{did}.box_inner", cid, "drawer_inner", f"抽屉盒前后板 {did}", box_material,
                box_outer_width - 2 * t, box_height, 2, box_aligned, {},
            ),
            self._panel(
                f"{cid}.drawer.{did}.box_bottom", cid, "drawer_bottom", f"抽屉底板 {did}", back_material,
                box_outer_width - 2 * t + 2 * DRAWER_GROOVE, box_depth - 2 * t + 2 * DRAWER_GROOVE, 1,
                back_material.grain and self._carcass_grain == "length", {},
            ),
        ]
        box_mid = z0 + DRAWER_LIFT + box_height / 2
        return panels, [box_mid - SYSTEM32_PITCH / 2, box_mid + SYSTEM32_PITCH / 2]
