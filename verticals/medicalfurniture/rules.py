"""医疗家具可加工性与院感规则的评估器。

每条规则都按规则包里的阈值与实测几何计算：层板与台面承载查表、门缝与圆角取窗口、
水电孔与池体开孔按孔位坐标复核、通风孔按面积占比判定。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import (
    FIRE_RANK,
    Item,
    fits_sheet,
    hole_center_distance,
    hole_edge_distance,
    hole_opening_gap,
    opening_edge_distance,
)

TOL = 1e-6

_MEASURES = {
    "height_mm": "height",
    "plinth_height_mm": "plinth_height",
    "counter_height_mm": "counter_height",
    "worktop_height_mm": "worktop_height",
    "seat_height_mm": "seat_height",
}


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _capacity(table: Mapping[str, Any], kind: str, thickness: float) -> float:
    """承载表查值：阈值里的板厚键是字符串，按数值比较。"""
    for key, value in (table.get(kind) or {}).items():
        try:
            nominal = float(key)
        except (TypeError, ValueError):  # pragma: no cover - 规则包写错时的兜底
            continue
        if abs(nominal - float(thickness)) <= 1e-6:
            return float(value)
    return 0.0


def antibacterial(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """面材必须声明抑菌率与耐消毒剂等级，并满足品类要求。"""
    table: Mapping[str, Mapping[str, Any]] = rule.threshold["categories"]
    default_rate = float(rule.threshold["default_min_rate"])
    offenders: list[dict[str, Any]] = []
    lowest: float | None = None
    for item in _items(ctx):
        requirement = table.get(item.category, {})
        min_rate = float(requirement.get("min_rate", default_rate))
        required = [str(value) for value in requirement.get("disinfectants", [])]
        for material in (item.body, item.worktop):
            if material is None:
                continue
            rate = material.antibacterial_rate
            if rate is None:
                offenders.append({"item": item.id, "material": material.id, "issue": "未声明抗菌等级"})
                continue
            lowest = rate if lowest is None else min(lowest, rate)
            if rate + TOL < min_rate:
                offenders.append(
                    {
                        "item": item.id,
                        "material": material.id,
                        "issue": "抑菌率不足",
                        "rate": rate,
                        "required": min_rate,
                    }
                )
            missing = [name for name in required if name not in material.disinfectants]
            if missing:
                offenders.append(
                    {"item": item.id, "material": material.id, "issue": "耐消毒剂等级不足", "missing": missing}
                )
    measured = {"checked": len(_items(ctx)), "min_rate": lowest}
    if offenders:
        return _bad(f"{len(offenders)} 处面材抗菌或耐消毒等级不合格", measured, {"offenders": offenders[:20]})
    return _ok("面材抑菌率与耐消毒剂等级满足品类要求", measured)


def cabinet_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """层板单层承载与整柜承载（层数 × 单层）不得超过材料与板厚的查表值。"""
    table: Mapping[str, Any] = rule.threshold["shelf_capacity"]
    offenders: list[dict[str, Any]] = []
    worst = 0.0
    for item in _items(ctx):
        if item.shelf_count <= 0:
            if item.shelf_load_kg > TOL or item.cabinet_load_kg > TOL:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "没有层板却声明了层板承载",
                        "shelf_load_kg": item.shelf_load_kg,
                        "cabinet_load_kg": item.cabinet_load_kg,
                    }
                )
            continue
        capacity = _capacity(table, item.body.kind, item.body.thickness)
        if capacity <= 0:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "板厚不在层板承载表内",
                    "kind": item.body.kind,
                    "thickness_mm": item.body.thickness,
                }
            )
            continue
        cabinet_capacity = item.shelf_count * capacity
        worst = max(worst, item.shelf_load_kg / capacity, item.cabinet_load_kg / cabinet_capacity)
        if item.shelf_load_kg - TOL > capacity:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "单层承载超限",
                    "shelf_load_kg": item.shelf_load_kg,
                    "capacity_kg": capacity,
                }
            )
        if item.cabinet_load_kg - TOL > cabinet_capacity:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "整柜承载超限",
                    "cabinet_load_kg": item.cabinet_load_kg,
                    "capacity_kg": round(cabinet_capacity, 3),
                }
            )
    measured = {"max_utilisation": round(worst, 3), "checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处层板或整柜承载不合格", measured, {"offenders": offenders[:20]})
    return _ok("层板单层承载与整柜承载在查表值内", measured)


def worktop_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面承载：人造石按厚度折算并要求不低于下限，不锈钢台面按板厚查表。"""
    factor = float(rule.threshold["solid_surface_factor"])
    min_capacity = float(rule.threshold["min_capacity_kg_m2"])
    fixed: Mapping[str, Any] = rule.threshold["ss304_capacity"]
    offenders: list[dict[str, Any]] = []
    worst = 0.0
    for item in _items(ctx):
        if item.worktop is None:
            if item.worktop_load_kg_m2 > TOL:
                offenders.append(
                    {"item": item.id, "issue": "没有台面却声明了台面承载", "worktop_load_kg_m2": item.worktop_load_kg_m2}
                )
            continue
        kind = item.worktop.kind
        thickness = item.worktop.thickness
        if kind == "solid_surface":
            capacity = thickness * factor
            if capacity + TOL < min_capacity:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "台面承载低于下限",
                        "capacity_kg_m2": round(capacity, 2),
                        "required_kg_m2": min_capacity,
                    }
                )
        else:
            capacity = _capacity(fixed, kind, thickness)
            if capacity <= 0:
                offenders.append(
                    {"item": item.id, "issue": "台面板厚不在承载表内", "kind": kind, "thickness_mm": thickness}
                )
                continue
        if capacity > 0:
            worst = max(worst, item.worktop_load_kg_m2 / capacity)
        if item.worktop_load_kg_m2 - TOL > capacity:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "台面承载超限",
                    "worktop_load_kg_m2": item.worktop_load_kg_m2,
                    "capacity_kg_m2": round(capacity, 2),
                }
            )
    measured = {"max_utilisation": round(worst, 3), "checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处台面承载不合格", measured, {"offenders": offenders[:20]})
    return _ok("台面承载在厚度折算值内", measured)


def ergonomic_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """人体工学高度窗口：按品类检查台面高度、工作台高度、座高、柜高与踢脚高度。"""
    windows: Mapping[str, Mapping[str, Sequence[float]]] = rule.threshold["windows"]
    offenders: list[dict[str, Any]] = []
    checked = 0
    for item in _items(ctx):
        for measure, bounds in windows.get(item.category, {}).items():
            low, high = float(bounds[0]), float(bounds[1])
            attribute = _MEASURES.get(str(measure))
            if attribute is None:  # pragma: no cover - 规则包写错时的兜底
                continue
            value = float(getattr(item, attribute))
            checked += 1
            if value + TOL < low or value - TOL > high:
                offenders.append(
                    {"item": item.id, "measure": str(measure), "value_mm": value, "window_mm": [low, high]}
                )
    measured = {"checked": checked}
    if offenders:
        return _bad(f"{len(offenders)} 处人体工学高度超窗", measured, {"offenders": offenders[:20]})
    return _ok("台面、工作台、座高与柜高均在人机窗口内", measured)


def clean_gap(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """洁净与防尘：门缝、抽屉面缝、可视缝隙，以及污物柜的脚踏与密封。"""
    door_low, door_high = (float(value) for value in rule.threshold["door_gap_mm"])
    drawer_max = float(rule.threshold["drawer_gap_max_mm"])
    visible_max = float(rule.threshold["max_visible_gap_mm"])
    sealed_categories = [str(value) for value in rule.threshold["sealed_categories"]]
    offenders: list[dict[str, Any]] = []
    worst = 0.0
    for item in _items(ctx):
        if item.door_count > 0 and (item.door_gap + TOL < door_low or item.door_gap - TOL > door_high):
            offenders.append(
                {
                    "item": item.id,
                    "issue": "门缝超出洁净窗口",
                    "door_gap_mm": item.door_gap,
                    "window_mm": [door_low, door_high],
                }
            )
        if item.drawer_count > 0 and item.drawer_gap - TOL > drawer_max:
            offenders.append(
                {"item": item.id, "issue": "抽屉面缝过大", "drawer_gap_mm": item.drawer_gap, "limit_mm": drawer_max}
            )
        visible = item.visible_gap_mm
        worst = max(worst, visible)
        if visible - TOL > visible_max:
            offenders.append(
                {"item": item.id, "issue": "可视缝隙过大", "visible_gap_mm": visible, "limit_mm": visible_max}
            )
        if item.category in sealed_categories:
            if not item.foot_pedal:
                offenders.append({"item": item.id, "issue": "污物柜必须带脚踏"})
            if not item.sealed:
                offenders.append({"item": item.id, "issue": "污物柜门必须密封"})
    measured = {"max_visible_gap_mm": round(worst, 3), "checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处洁净或防尘不合格", measured, {"offenders": offenders[:20]})
    return _ok("门缝、抽屉缝与可视缝隙在防尘窗口内", measured)


def fire_rating(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """防火等级：声明等级必须与材料大类一致，并满足品类最低要求。"""
    ratings: Mapping[str, Any] = rule.threshold["ratings"]
    minimum: Mapping[str, Any] = rule.threshold["min_rating_by_category"]
    default_min = str(rule.threshold["default_min_rating"])
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        required = str(minimum.get(item.category, default_min))
        for material in item.materials:
            expected = ratings.get(material.kind)
            if expected is not None and material.fire_rating != str(expected):
                offenders.append(
                    {
                        "item": item.id,
                        "material": material.id,
                        "issue": "防火等级与材料不符",
                        "declared": material.fire_rating,
                        "expected": str(expected),
                    }
                )
            if FIRE_RANK.get(material.fire_rating, -1) < FIRE_RANK.get(required, 0):
                offenders.append(
                    {
                        "item": item.id,
                        "material": material.id,
                        "issue": "防火等级低于品类要求",
                        "declared": material.fire_rating,
                        "required": required,
                    }
                )
    measured = {"checked": len(_items(ctx)), "default_min_rating": default_min}
    if offenders:
        return _bad(f"{len(offenders)} 处防火等级不合格", measured, {"offenders": offenders[:20]})
    return _ok("材料防火等级与牌号一致且满足品类要求", measured)


def utility_holes(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面水电孔与龙头孔：到台面边净距、孔心间距与孔径。"""
    min_edge = float(rule.threshold["min_edge_mm"])
    min_spacing = float(rule.threshold["min_spacing_mm"])
    low, high = (float(value) for value in rule.threshold["diameter_mm"])
    offenders: list[dict[str, Any]] = []
    worst_edge: float | None = None
    worst_spacing: float | None = None
    diameters: set[float] = set()
    for item in _items(ctx):
        parts = {part.id: part for part in item.parts}
        holes = item.utility_holes
        for hole in holes:
            part = parts.get(hole.part_id)
            if part is None:  # pragma: no cover - 孔只会引用已存在的部件
                continue
            distance = hole_edge_distance(hole, part)
            worst_edge = distance if worst_edge is None else min(worst_edge, distance)
            diameters.add(round(hole.diameter, 3))
            if distance + TOL < min_edge:
                offenders.append(
                    {"item": item.id, "hole": hole.id, "issue": "孔到台面边过近", "edge_mm": round(distance, 2)}
                )
            if hole.diameter + TOL < low or hole.diameter - TOL > high:
                offenders.append(
                    {
                        "item": item.id,
                        "hole": hole.id,
                        "issue": "孔径超出范围",
                        "diameter_mm": hole.diameter,
                        "window_mm": [low, high],
                    }
                )
        for index, first in enumerate(holes):
            for second in holes[index + 1 :]:
                if first.part_id != second.part_id:
                    continue
                gap = hole_center_distance(first, second)
                worst_spacing = gap if worst_spacing is None else min(worst_spacing, gap)
                if gap + TOL < min_spacing:
                    offenders.append(
                        {
                            "item": item.id,
                            "holes": [first.id, second.id],
                            "issue": "孔间距过小",
                            "spacing_mm": round(gap, 2),
                        }
                    )
    measured = {
        "min_edge_mm": None if worst_edge is None else round(worst_edge, 2),
        "min_spacing_mm": None if worst_spacing is None else round(worst_spacing, 2),
        "diameters_mm": sorted(diameters),
    }
    if offenders:
        return _bad(f"{len(offenders)} 处水电孔不合格", measured, {"offenders": offenders[:20]})
    return _ok("水电孔边距、间距与孔径合格", measured)


def sink_cutout(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """洗手池开孔：到台面边净距、面积占比，以及龙头孔与池孔的净距。"""
    min_edge = float(rule.threshold["min_edge_mm"])
    max_ratio = float(rule.threshold["max_area_ratio"])
    min_gap = float(rule.threshold["min_faucet_gap_mm"])
    offenders: list[dict[str, Any]] = []
    worst_ratio = 0.0
    checked = 0
    for item in _items(ctx):
        opening = item.sink_opening
        worktop = item.part("worktop")
        if opening is None or worktop is None:
            continue
        checked += 1
        margin = opening_edge_distance(opening, worktop)
        if margin + TOL < min_edge:
            offenders.append(
                {"item": item.id, "issue": "池体开孔离台面边过近", "edge_mm": round(margin, 2), "limit_mm": min_edge}
            )
        ratio = item.sink_cutout_ratio
        worst_ratio = max(worst_ratio, ratio)
        if ratio - TOL > max_ratio:
            offenders.append(
                {"item": item.id, "issue": "池体开孔面积占比过大", "ratio": round(ratio, 4), "limit": max_ratio}
            )
        faucets = item.faucet_holes
        if not faucets:
            offenders.append({"item": item.id, "issue": "洗手池柜缺少龙头孔"})
        for hole in faucets:
            gap = hole_opening_gap(hole, opening)
            if gap + TOL < min_gap:
                offenders.append(
                    {"item": item.id, "hole": hole.id, "issue": "龙头孔与池孔过近", "gap_mm": round(gap, 2)}
                )
    measured = {"checked": checked, "max_area_ratio": round(worst_ratio, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 处洗手池开孔不合格", measured, {"offenders": offenders[:20]})
    return _ok("洗手池开孔边距、面积占比与龙头孔净距合格", measured)


def corner_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """外露圆角：下限按品类（人流接触面更严），上限按面板板厚。"""
    min_radius = float(rule.threshold["min_radius_mm"])
    contact_min = float(rule.threshold["contact_min_radius_mm"])
    contact = [str(value) for value in rule.threshold["contact_categories"]]
    sheet_factor = float(rule.threshold["sheet_metal_factor"])
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        panel = item.corner_panel
        low = contact_min if item.category in contact else min_radius
        factor = sheet_factor if panel.kind == "ss304" else 1.0
        high = panel.thickness * factor
        radius = item.corner_radius
        if radius + TOL < low or radius - TOL > high:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "圆角半径超出窗口",
                    "radius_mm": radius,
                    "window_mm": [low, round(high, 3)],
                    "panel": panel.id,
                }
            )
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处外露圆角不合格", measured, {"offenders": offenders[:20]})
    return _ok("外露圆角在板厚与人机窗口内", measured)


def door_hinge(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """铰链数必须覆盖门高分档要求。"""
    bands: Sequence[Mapping[str, Any]] = rule.threshold["bands"]
    offenders: list[dict[str, Any]] = []
    checked = 0
    for item in _items(ctx):
        if item.door_count <= 0:
            continue
        checked += 1
        required = int(bands[-1]["hinges"])
        for band in bands:
            if item.door_height_mm <= float(band["max_door_height_mm"]) + TOL:
                required = int(band["hinges"])
                break
        if item.hinges_per_door < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "铰链数不足",
                    "door_height_mm": item.door_height_mm,
                    "hinges_per_door": item.hinges_per_door,
                    "required": required,
                }
            )
    measured = {"checked": checked}
    if offenders:
        return _bad(f"{len(offenders)} 处门铰链数不足", measured, {"offenders": offenders[:20]})
    return _ok("铰链数与门高分档匹配", measured)


def ventilation(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """被服柜通风百叶孔：数量与面积占比必须在通风与防尘窗口内。"""
    categories = [str(value) for value in rule.threshold["vent_categories"]]
    min_ratio = float(rule.threshold["min_area_ratio"])
    max_ratio = float(rule.threshold["max_area_ratio"])
    min_holes = int(rule.threshold["min_holes"])
    offenders: list[dict[str, Any]] = []
    worst = 0.0
    for item in _items(ctx):
        if item.category not in categories:
            if item.vent_holes:
                offenders.append({"item": item.id, "issue": "非通风品类不应开百叶孔"})
            continue
        ratio = item.vent_area_ratio
        worst = max(worst, ratio)
        if item.vent_hole_count < min_holes:
            offenders.append(
                {"item": item.id, "issue": "通风孔数量不足", "holes": item.vent_hole_count, "required": min_holes}
            )
        if ratio + TOL < min_ratio or ratio - TOL > max_ratio:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "通风孔面积占比超出窗口",
                    "ratio": round(ratio, 5),
                    "window": [min_ratio, max_ratio],
                }
            )
    measured = {"max_area_ratio": round(worst, 5), "checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处通风百叶孔不合格", measured, {"offenders": offenders[:20]})
    return _ok("通风百叶孔面积占比在窗口内", measured)


def edge_band_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    thickness = float(ctx.design["process"]["edge_band_thickness_mm"])
    measured = {"edge_band_thickness_mm": thickness, "range_mm": [low, high]}
    if thickness + TOL < low or thickness - TOL > high:
        return _bad(f"封边条厚度 {thickness:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("封边条厚度在工艺窗口内", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块下料部件都要放得进标准板（允许旋转 90°）。"""
    standard_length = float(rule.threshold["sheet_length_mm"])
    standard_width = float(rule.threshold["sheet_width_mm"])
    offenders: list[dict[str, Any]] = []
    longest = 0.0
    checked = 0
    for item in _items(ctx):
        for part in item.sheet_parts:
            material = item.material_of(part.material_id)
            if material is None:  # pragma: no cover - 部件只会引用已存在的材料
                continue
            checked += 1
            longest = max(longest, part.length, part.width)
            if not fits_sheet(part.length, part.width, material.sheet_length, material.sheet_width):
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "部件放不进材料标准板",
                        "size_mm": [part.length, part.width],
                        "sheet_mm": [material.sheet_length, material.sheet_width],
                    }
                )
            elif not fits_sheet(part.length, part.width, standard_length, standard_width):
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "部件放不进 2440×1220 标准板",
                        "size_mm": [part.length, part.width],
                    }
                )
    measured = {"checked": checked, "max_part_mm": round(longest, 1)}
    if offenders:
        return _bad(f"{len(offenders)} 块部件放不进标准板", measured, {"offenders": offenders[:20]})
    return _ok("全部下料部件放得进标准板", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


RULE_EVALUATORS = {
    "ANTIBACTERIAL": antibacterial,
    "CABINET_LOAD": cabinet_load,
    "WORKTOP_LOAD": worktop_load,
    "ERGONOMIC_HEIGHT": ergonomic_height,
    "CLEAN_GAP": clean_gap,
    "FIRE_RATING": fire_rating,
    "UTILITY_HOLES": utility_holes,
    "SINK_CUTOUT": sink_cutout,
    "CORNER_RADIUS": corner_radius,
    "DOOR_HINGE": door_hinge,
    "VENTILATION": ventilation,
    "EDGE_BAND_SPEC": edge_band_spec,
    "SHEET_FIT": sheet_fit,
    "SHEET_SPACING_RANGE": sheet_spacing,
}
