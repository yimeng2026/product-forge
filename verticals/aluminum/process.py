"""铝型材/门窗工艺引擎：设计 → 型材切割清单、玻璃/窗台板、五金、排水孔与抗风压。

外框成品尺寸 = 洞口尺寸 − 2×安装间隙；内口尺寸 = 外框 − 2×系列面宽；内口按行列数
分成格。每格生成一块玻璃，前若干格是开启扇；推拉窗每格两樘推拉扇。外框与非推拉
扇按 45° 组角，推拉扇、中梃与窗台板收边按 90° 下料。抗风压、玻璃厚度与结构胶都在
这里按风荷载算一次，规则包再独立复核。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .model import (
    CATEGORY_SPEC,
    HARDWARE_CATALOG,
    DesignError,
    GlassMaterial,
    Hardware,
    Hole,
    Item,
    Panel,
    PanelMaterial,
    Pane,
    ProfileCut,
    ProfileMaterial,
    glass_deflection,
    hole_edge_distance,
    load_materials,
    mitered_frame_count,
    profile_deflection,
    required_corner_cleats,
    required_glass_thickness,
    wind_pressure,
)

SLIDING_OVERLAP_MM = 20.0
SLIDING_TRACK_GAP_MM = 20.0
HARDWARE_HOLE_DIAMETER_MM = 8.0
DRAIN_HOLE_INSET_MM = 20.0
HARDWARE_HOLE_INSET_MM = 40.0


class AluminumProcessEngine:
    def process(self, design: Mapping[str, Any], params: Mapping[str, Any] | None = None) -> list[Item]:
        materials = load_materials(design)
        wind = design["wind"]
        wind_pressure_kpa = wind_pressure(float(wind["basic_wind_pressure_kn_m2"]), float(wind["height_m"]))
        items: list[Item] = []
        seen: set[str] = set()
        for raw in design["items"]:
            item = self._item(raw, materials, design, wind_pressure_kpa)
            if item.id in seen:
                raise DesignError(f"单件编号重复：{item.id}")
            seen.add(item.id)
            items.append(item)
        if not items:
            raise DesignError("设计中没有单件")
        return items

    def _item(
        self,
        raw: Mapping[str, Any],
        materials: dict[str, Any],
        design: Mapping[str, Any],
        wk: float,
    ) -> Item:
        item_id = str(raw["id"])
        category = str(raw["category"])
        if category not in CATEGORY_SPEC:
            raise DesignError(f"单件 {item_id} 的品类未知：{category}")
        spec = CATEGORY_SPEC[category]
        opening = str(spec["opening"])

        profile_id = str(raw["material"])
        profile = materials.get(profile_id)
        if not isinstance(profile, ProfileMaterial):
            raise DesignError(f"单件 {item_id} 的型材材料不存在：{profile_id}")

        glass_id = str(raw.get("glass_material", ""))
        glass: GlassMaterial | None = None
        if glass_id:
            candidate = materials.get(glass_id)
            if not isinstance(candidate, GlassMaterial):
                raise DesignError(f"单件 {item_id} 的玻璃材料不存在：{glass_id}")
            glass = candidate
        if category != "sill_board" and glass is None:
            raise DesignError(f"单件 {item_id} 缺少玻璃材料")

        panel_id = str(raw.get("panel_material", ""))
        panel: PanelMaterial | None = None
        if panel_id:
            candidate = materials.get(panel_id)
            if not isinstance(candidate, PanelMaterial):
                raise DesignError(f"单件 {item_id} 的板材材料不存在：{panel_id}")
            panel = candidate
        if category == "sill_board" and panel is None:
            raise DesignError(f"窗台板 {item_id} 缺少板材材料")

        width = float(raw["width_mm"])
        height = float(raw["height_mm"])
        quantity = int(raw["quantity"])
        if min(width, height) <= 0:
            raise DesignError(f"单件 {item_id} 的宽高必须为正")
        if not 1 <= quantity <= 50:
            raise DesignError(f"单件 {item_id} 的数量必须在 1 到 50 之间")

        columns = int(raw["columns"])
        rows = int(raw["rows"])
        sash_count = int(raw["sash_count"])
        sill_height = float(raw.get("sill_height_mm", 0.0))
        if sill_height < 0:
            raise DesignError(f"单件 {item_id} 的窗台高度不能为负")

        water_grade = int(raw["water_tightness_grade"])
        air_grade = int(raw["air_tightness_grade"])
        for name, value in (("水密", water_grade), ("气密", air_grade)):
            if not 0 <= value <= 8:
                raise DesignError(f"单件 {item_id} 的{name}等级必须在 0 到 8 之间")

        gap = float(design["process"]["install_gap_mm"])
        face = profile.face_width
        if category == "sill_board":
            frame_width = width
            frame_height = height
            inner_width = inner_height = 0.0
            cell_width = cell_height = 0.0
            sash_width = sash_height = 0.0
            if sash_count != 0:
                raise DesignError(f"窗台板 {item_id} 不应有开启扇")
        else:
            frame_width = width - 2.0 * gap
            frame_height = height - 2.0 * gap
            inner_width = frame_width - 2.0 * face
            inner_height = frame_height - 2.0 * face
            if inner_width <= 0 or inner_height <= 0:
                raise DesignError(f"单件 {item_id} 的内口尺寸不为正，型材面宽或安装间隙过大")
            if columns < 1 or rows < 1:
                raise DesignError(f"单件 {item_id} 的行列数必须为正")
            cell_width = inner_width / columns
            cell_height = inner_height / rows
            if opening == "sliding":
                expected = 2 * columns * rows
                if sash_count != expected:
                    raise DesignError(f"推拉窗 {item_id} 的扇数应为 {expected}，实际 {sash_count}")
                sash_width = cell_width / 2.0 + SLIDING_OVERLAP_MM
                sash_height = cell_height - SLIDING_TRACK_GAP_MM
            elif opening == "fixed":
                if sash_count != 0:
                    raise DesignError(f"固定/幕墙单件 {item_id} 不应有开启扇")
                sash_width = cell_width
                sash_height = cell_height
            else:
                if not 0 <= sash_count <= columns * rows:
                    raise DesignError(f"单件 {item_id} 的开启扇数超出格数")
                sash_width = cell_width
                sash_height = cell_height
            if sash_width <= 0 or sash_height <= 0:
                raise DesignError(f"单件 {item_id} 的开启扇尺寸不为正")

        panes = self._panes(item_id, category, opening, glass, cell_width, cell_height, columns, rows, sash_count, sash_width, sash_height, face)
        panels = self._panels(item_id, category, panel, width, height)
        cuts = self._cuts(item_id, category, opening, profile, frame_width, frame_height, inner_width, inner_height, columns, rows, sash_count, sash_width, sash_height, width, height, panes)

        hardware = self._hardware(item_id, raw.get("hardware") or [])

        mitered = mitered_frame_count(category, sash_count)
        cleats_required = required_corner_cleats(category, sash_count)
        cleats = int(raw["corner_cleats"])
        if cleats < 0:
            raise DesignError(f"单件 {item_id} 的组角角码数量不能为负")

        if category == "sill_board":
            drain_units = 0
            drain_unit_width = 0.0
        elif opening == "sliding":
            drain_units = 2 * columns * rows
            drain_unit_width = sash_width
        else:
            drain_units = columns * rows
            drain_unit_width = cell_width
        drain_per_unit = int(raw["drain_holes_per_unit"])
        drain_diameter = float(raw["drain_hole_diameter_mm"])
        if drain_per_unit < 1:
            raise DesignError(f"单件 {item_id} 的每扇排水孔数至少为 1")
        if drain_diameter <= 0:
            raise DesignError(f"单件 {item_id} 的排水孔直径必须为正")
        drain_spacing = drain_unit_width / (drain_per_unit - 1) if drain_per_unit > 1 else 0.0

        holes = self._holes(item_id, panes, drain_per_unit, drain_diameter)

        if panes:
            worst_glass, glass_span = max((glass_deflection(pane, wk) for pane in panes), key=lambda row: row[0])
            required_thickness = max(required_glass_thickness(pane.area_m2, wk) for pane in panes)
            profile_value, profile_span, tributary = profile_deflection(
                _DeflectionInput(profile, frame_width, frame_height, cell_width, cell_height), wk
            )
        else:
            worst_glass, glass_span, required_thickness = 0.0, 0.0, 0.0
            profile_value, profile_span, tributary = 0.0, 0.0, 0.0
        deflection_limit = profile_span / 175.0 if profile_span > 0 else 0.0

        if category == "curtain_wall" and panes:
            glue_width = max(6.0, max(round(wk * min(pane.width, pane.height) / 1000.0 * 3.0, 1) for pane in panes))
            mullion_spacing = cell_width
            transom_spacing = cell_height
        else:
            glue_width = 0.0
            mullion_spacing = 0.0
            transom_spacing = 0.0

        return Item(
            id=item_id,
            name=str(raw["name"]),
            category=category,
            opening=opening,
            quantity=quantity,
            width=width,
            height=height,
            profile=profile,
            glass=glass,
            panel=panel,
            columns=columns,
            rows=rows,
            sash_count=sash_count,
            sash_width=sash_width,
            sash_height=sash_height,
            frame_width=frame_width,
            frame_height=frame_height,
            inner_width=inner_width,
            inner_height=inner_height,
            cell_width=cell_width,
            cell_height=cell_height,
            sill_height=sill_height,
            water_grade=water_grade,
            air_grade=air_grade,
            wind_pressure_kpa=wk,
            profile_span=profile_span,
            tributary_width=tributary,
            profile_deflection=profile_value,
            glass_span=glass_span,
            glass_deflection=worst_glass,
            deflection_limit=deflection_limit,
            required_glass_thickness=required_thickness,
            corner_cleats=cleats,
            required_corner_cleats=cleats_required,
            mitered_frames=mitered,
            drain_units=drain_units,
            drain_unit_width=drain_unit_width,
            drain_holes_per_unit=drain_per_unit,
            drain_hole_diameter=drain_diameter,
            drain_spacing=drain_spacing,
            mullion_spacing=mullion_spacing,
            transom_spacing=transom_spacing,
            structural_glue_width=glue_width,
            profile_cuts=cuts,
            panes=panes,
            panels=panels,
            hardware=hardware,
            holes=holes,
        )

    @staticmethod
    def _panes(
        item_id: str,
        category: str,
        opening: str,
        glass: GlassMaterial | None,
        cell_width: float,
        cell_height: float,
        columns: int,
        rows: int,
        sash_count: int,
        sash_width: float,
        sash_height: float,
        face: float,
    ) -> tuple[Pane, ...]:
        if category == "sill_board" or glass is None:
            return ()
        sash_face = max(36.0, face * 0.6)
        panes: list[Pane] = []
        cells = columns * rows
        if opening == "sliding":
            pane_width = sash_width - 2.0 * sash_face
            pane_height = sash_height - 2.0 * sash_face
            if pane_width <= 0 or pane_height <= 0:
                raise DesignError(f"单件 {item_id} 的推拉扇玻璃尺寸不为正")
            for _ in range(cells):
                for _ in range(2):
                    panes.append(_pane(item_id, len(panes) + 1, "推拉扇玻璃", pane_width, pane_height, glass))
        else:
            fixed_width = cell_width - 2.0 * face
            fixed_height = cell_height - 2.0 * face
            opening_width = sash_width - 2.0 * sash_face
            opening_height = sash_height - 2.0 * sash_face
            if fixed_width <= 0 or fixed_height <= 0 or opening_width <= 0 or opening_height <= 0:
                raise DesignError(f"单件 {item_id} 的玻璃尺寸不为正，型材面宽过大")
            for cell in range(cells):
                if cell < sash_count:
                    panes.append(_pane(item_id, len(panes) + 1, "开启扇玻璃", opening_width, opening_height, glass))
                else:
                    panes.append(_pane(item_id, len(panes) + 1, "固定玻璃", fixed_width, fixed_height, glass))
        return tuple(panes)

    @staticmethod
    def _panels(item_id: str, category: str, panel: PanelMaterial | None, width: float, height: float) -> tuple[Panel, ...]:
        if category != "sill_board" or panel is None:
            return ()
        return (Panel(f"{item_id}-B1", "窗台板", width, height, 1, panel.id, panel.thickness),)

    @staticmethod
    def _cuts(
        item_id: str,
        category: str,
        opening: str,
        profile: ProfileMaterial,
        frame_width: float,
        frame_height: float,
        inner_width: float,
        inner_height: float,
        columns: int,
        rows: int,
        sash_count: int,
        sash_width: float,
        sash_height: float,
        width: float,
        height: float,
        panes: Sequence[Pane],
    ) -> tuple[ProfileCut, ...]:
        rows_out: dict[tuple[str, float, int], int] = {}

        def add(purpose: str, length: float, angle: int, quantity: int) -> None:
            if quantity <= 0:
                return
            key = (purpose, round(length, 3), angle)
            rows_out[key] = rows_out.get(key, 0) + quantity

        if category == "sill_board":
            add("窗台板收边长边", width, 90, 2)
            add("窗台板收边短边", height, 90, 2)
        else:
            add("外框横料", frame_width, 45, 2)
            add("外框竖料", frame_height, 45, 2)
            add("中梃", inner_height, 90, columns - 1)
            add("横梃", inner_width, 90, rows - 1)
            if sash_count > 0:
                angle = 90 if opening == "sliding" else 45
                add("开启扇横料", sash_width, angle, 2 * sash_count)
                add("开启扇竖料", sash_height, angle, 2 * sash_count)
            for pane in panes:
                add("压条横", pane.width, 45, 2 * pane.quantity)
                add("压条竖", pane.height, 45, 2 * pane.quantity)

        cuts: list[ProfileCut] = []
        for index, ((purpose, length, angle), quantity) in enumerate(rows_out.items(), start=1):
            cuts.append(
                ProfileCut(
                    id=f"{item_id}-C{index}",
                    purpose=purpose,
                    length=length,
                    angle=angle,
                    quantity=quantity,
                    material_id=profile.id,
                    series=profile.series,
                    wall_thickness=profile.wall_thickness,
                    weight_per_m=profile.weight_per_m,
                )
            )
        if not cuts:
            raise DesignError(f"单件 {item_id} 没有型材切割行")
        return tuple(cuts)

    @staticmethod
    def _hardware(item_id: str, raw_rows: Sequence[Mapping[str, Any]]) -> tuple[Hardware, ...]:
        rows: list[Hardware] = []
        seen: set[str] = set()
        for raw in raw_rows:
            kind = str(raw["kind"])
            if kind not in HARDWARE_CATALOG:
                raise DesignError(f"单件 {item_id} 的五金种类未知：{kind}")
            if str(raw["id"]) in seen:
                raise DesignError(f"单件 {item_id} 的五金编号重复：{raw['id']}")
            seen.add(str(raw["id"]))
            quantity = int(raw["quantity"])
            if quantity < 1:
                raise DesignError(f"单件 {item_id} 的五金 {raw['id']} 数量必须为正")
            catalog = HARDWARE_CATALOG[kind]
            rows.append(
                Hardware(
                    id=str(raw["id"]),
                    kind=kind,
                    name=str(catalog["name"]),
                    quantity=quantity,
                    unit=str(catalog["unit"]),
                    unit_price=float(catalog["price"]),
                )
            )
        return tuple(rows)

    @staticmethod
    def _holes(item_id: str, panes: Sequence[Pane], drain_per_unit: int, drain_diameter: float) -> tuple[Hole, ...]:
        holes: list[Hole] = []

        def add(part_id: str, x: float, y: float, diameter: float, kind: str) -> None:
            holes.append(Hole(f"H{len(holes) + 1}", part_id, x, y, diameter, kind))

        for pane in panes:
            if pane.width <= 2.0 * HARDWARE_HOLE_INSET_MM or pane.height <= 2.0 * HARDWARE_HOLE_INSET_MM:
                raise DesignError(f"单件 {item_id} 的玻璃过小，放不下五金孔")
            for index in range(1, drain_per_unit + 1):
                x = pane.width * index / (drain_per_unit + 1)
                add(pane.id, x, DRAIN_HOLE_INSET_MM, drain_diameter, "drain")
            for x, y in (
                (HARDWARE_HOLE_INSET_MM, HARDWARE_HOLE_INSET_MM),
                (pane.width - HARDWARE_HOLE_INSET_MM, HARDWARE_HOLE_INSET_MM),
                (HARDWARE_HOLE_INSET_MM, pane.height - HARDWARE_HOLE_INSET_MM),
                (pane.width - HARDWARE_HOLE_INSET_MM, pane.height - HARDWARE_HOLE_INSET_MM),
            ):
                add(pane.id, x, y, HARDWARE_HOLE_DIAMETER_MM, "hardware")

        by_id = {pane.id: pane for pane in panes}
        for hole in holes:
            pane = by_id[hole.part_id]
            if hole_edge_distance(hole, pane.width, pane.height) < -1e-9:
                raise DesignError(f"单件 {item_id} 的孔 {hole.id} 超出玻璃范围")
        return tuple(holes)


class _DeflectionInput:
    """适配 ``profile_deflection`` 需要的几何字段。"""

    def __init__(self, profile: ProfileMaterial, frame_width: float, frame_height: float, cell_width: float, cell_height: float) -> None:
        self.profile = profile
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.cell_width = cell_width
        self.cell_height = cell_height


def _pane(item_id: str, index: int, role: str, width: float, height: float, glass: GlassMaterial) -> Pane:
    return Pane(
        id=f"{item_id}-G{index}",
        role=role,
        width=width,
        height=height,
        quantity=1,
        material_id=glass.id,
        build=glass.build,
        glass_type=glass.glass_type,
        pane_thickness=glass.pane_thickness,
    )
