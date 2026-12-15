"""办公家具可加工性规则的评估器。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import Item, Material, required_cable_holes as cable_holes_for, required_screen_modules

TOL = 1e-6


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _out_of_band(value: float, band: Sequence[float]) -> bool:
    low, high = float(band[0]), float(band[1])
    return value + TOL < low or value - TOL > high


def _selected(items: Sequence[Item], structures: Sequence[str]) -> list[Item]:
    allowed = {str(value) for value in structures}
    return [item for item in items if item.structure in allowed]


def _all_materials(items: Sequence[Item]) -> list[Material]:
    seen: dict[str, Material] = {}
    for item in items:
        for material in item.materials:
            seen.setdefault(material.id, material)
    return list(seen.values())


def desk_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """桌类台面高必须落在 720–750 mm 的办公人机窗口内。"""
    cfg: Mapping[str, Any] = rule.threshold
    band = cfg["height_mm"]
    offenders: list[dict[str, Any]] = []
    heights: list[float] = []
    for item in _selected(_items(ctx), cfg["structures"]):
        heights.append(round(item.height, 2))
        if _out_of_band(item.height, band):
            offenders.append(
                {"item": item.id, "height_mm": round(item.height, 2), "band_mm": [float(v) for v in band]}
            )
    measured = {"heights_mm": sorted(set(heights))}
    if offenders:
        return _bad(f"{len(offenders)} 张桌子的台面高超出 720–750 mm", measured, {"offenders": offenders})
    return _ok("台面高落在办公人机窗口内", measured)


def knee_clearance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """桌下净空：净高 = 台面高 − 台面厚 − 横梁高，净宽与净深按侧板、前挡板厚扣减。"""
    cfg: Mapping[str, Any] = rule.threshold
    offenders: list[dict[str, Any]] = []
    worst = None
    for item in _selected(_items(ctx), cfg["structures"]):
        height = item.knee_clearance_height
        width = item.knee_clearance_width
        depth = item.knee_clearance_depth
        worst = height if worst is None else min(worst, height)
        for name, value, key in (
            ("净高", height, "min_height_mm"),
            ("净宽", width, "min_width_mm"),
            ("净深", depth, "min_depth_mm"),
        ):
            limit = float(cfg[key])
            if value + TOL < limit:
                offenders.append(
                    {"item": item.id, "issue": f"桌下{name}不足", "value_mm": round(value, 2), "required_mm": limit}
                )
    measured = {"min_clearance_height_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 处桌下净空不足", measured, {"offenders": offenders})
    return _ok("桌下净高、净宽与净深均满足办公使用要求", measured)


def cable_management(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """走线孔：数量按台面长度每 1.2 m 一个，孔径 60–80 mm，孔边距不小于 50 mm。"""
    cfg: Mapping[str, Any] = rule.threshold
    diameter_band = cfg["diameter_mm"]
    min_edge = float(cfg["min_edge_margin_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _selected(_items(ctx), cfg["structures"]):
        count = item.cable_hole_count
        required = max(cable_holes_for(item.width), 1)
        rows.append({"item": item.id, "holes": count, "required": required})
        if count < required:
            offenders.append(
                {"item": item.id, "issue": "走线孔数量不足", "holes": count, "required": required, "width_mm": item.width}
            )
        if count > 0:
            if _out_of_band(item.cable_hole_diameter, diameter_band):
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "走线孔孔径不合格",
                        "diameter_mm": item.cable_hole_diameter,
                        "band_mm": [float(v) for v in diameter_band],
                    }
                )
            if item.cable_hole_edge_margin + TOL < min_edge:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "走线孔边距不足",
                        "edge_margin_mm": item.cable_hole_edge_margin,
                        "required_mm": min_edge,
                    }
                )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处走线孔不合格", measured, {"offenders": offenders})
    return _ok("走线孔数量、孔径与边距合格", measured)


def screen_module(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """屏风模块：单块宽 ≤ 1200、高 ≤ 1800，模块数 = ceil(总宽 / 1200)。"""
    cfg: Mapping[str, Any] = rule.threshold
    max_width = float(cfg["max_module_width_mm"])
    max_height = float(cfg["max_height_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _selected(_items(ctx), cfg["structures"]):
        if item.screen_width <= 0:
            continue
        required = required_screen_modules(item.screen_width)
        rows.append(
            {
                "item": item.id,
                "screen_width_mm": item.screen_width,
                "module_width_mm": item.module_width,
                "modules": item.module_count,
                "required": required,
            }
        )
        if item.module_width - TOL > max_width:
            offenders.append(
                {"item": item.id, "issue": "单块屏风过宽", "module_width_mm": item.module_width, "max_mm": max_width}
            )
        if item.screen_height - TOL > max_height:
            offenders.append(
                {"item": item.id, "issue": "屏风过高", "screen_height_mm": item.screen_height, "max_mm": max_height}
            )
        if item.module_count != required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "屏风模块数不足",
                    "modules": item.module_count,
                    "required": required,
                    "screen_width_mm": item.screen_width,
                }
            )
        if item.module_width * item.module_count + TOL < item.screen_width:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "模块宽度不足覆盖总宽",
                    "cover_mm": round(item.module_width * item.module_count, 1),
                    "screen_width_mm": item.screen_width,
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处屏风模块不合格", measured, {"offenders": offenders})
    return _ok("屏风模块宽度、高度与模块数合格", measured)


def _capacity(table: Mapping[str, Any], kind: str, thickness: float) -> float:
    row = table.get(kind) or {}
    for key, value in row.items():
        if abs(float(key) - float(thickness)) <= TOL:
            return float(value)
    return 0.0


def cabinet_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """层板承载按板厚折算，整柜承载 = 层数 × 单层；标称层载不得超过单层承载。"""
    cfg: Mapping[str, Any] = rule.threshold
    table: Mapping[str, Any] = cfg["capacity_by_kind"]
    min_shelves = int(cfg["min_shelves"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _selected(_items(ctx), cfg["structures"]):
        capacity = _capacity(table, item.material.kind, item.thickness)
        rows.append(
            {
                "item": item.id,
                "kind": item.material.kind,
                "thickness_mm": item.thickness,
                "capacity_kg": capacity,
                "shelves": item.shelf_count,
            }
        )
        if capacity <= 0:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "该材料与板厚未定义层板承载",
                    "kind": item.material.kind,
                    "thickness_mm": item.thickness,
                }
            )
            continue
        if item.shelf_count < min_shelves:
            offenders.append({"item": item.id, "issue": "层板数量不足", "shelves": item.shelf_count, "min": min_shelves})
        if item.shelf_load_kg - TOL > capacity:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "标称层载超过单层承载",
                    "shelf_load_kg": item.shelf_load_kg,
                    "capacity_kg": capacity,
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处柜体承载不合格", measured, {"offenders": offenders})
    return _ok("层板承载与整柜承载满足板厚折算", measured)


def anti_tip(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """防倾倒：门/抽屉同时开启不超过 1 个，否则配重需达到柜重的 10%。"""
    cfg: Mapping[str, Any] = rule.threshold
    ratio = float(cfg["counterweight_ratio"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _selected(_items(ctx), cfg["structures"]):
        required = ratio * item.weight_kg
        rows.append(
            {
                "item": item.id,
                "open_drawers": item.open_drawers,
                "counterweight_kg": item.counterweight_kg,
                "required_kg": round(required, 2),
            }
        )
        if item.open_drawers <= 1:
            continue
        if item.counterweight_kg + TOL < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "同时开启多件且配重不足",
                    "open_drawers": item.open_drawers,
                    "counterweight_kg": item.counterweight_kg,
                    "required_kg": round(required, 2),
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 台柜体存在倾倒风险", measured, {"offenders": offenders})
    return _ok("同时开启数与配重满足防倾倒要求", measured)


def fire_rating(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """防火等级：板材 B1、钢件 A2、布艺 B1、铝 A2，材料申报值必须与材料类型一致。"""
    table: Mapping[str, str] = rule.threshold["required"]
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for material in _all_materials(_items(ctx)):
        required = table.get(material.kind)
        rows.append({"material": material.id, "kind": material.kind, "fire_rating": material.fire_rating})
        if required is None:
            offenders.append({"material": material.id, "issue": "该材料类型未定义防火等级", "kind": material.kind})
        elif material.fire_rating != required:
            offenders.append(
                {
                    "material": material.id,
                    "issue": "防火等级与材料类型不符",
                    "kind": material.kind,
                    "fire_rating": material.fire_rating,
                    "required": required,
                }
            )
    measured = {"materials": rows}
    if offenders:
        return _bad(f"{len(offenders)} 种材料防火等级不合格", measured, {"offenders": offenders})
    return _ok("板材、钢件、布艺与铝型材的防火等级匹配", measured)


def hardware_hole(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """五金孔位：32 mm 系统孔、孔边距 37 mm、孔径 5 mm，铰链按门高，滑轨与抽屉深匹配。"""
    cfg: Mapping[str, Any] = rule.threshold
    pitch = float(cfg["spacing_mm"])
    offset = float(cfg["offset_mm"])
    diameter = float(cfg["diameter_mm"])
    tolerance = float(cfg["tolerance_mm"])
    threshold_height = float(cfg["hinge_door_threshold_mm"])
    hinges_low = int(cfg["hinges_low"])
    hinges_tall = int(cfg["hinges_tall"])
    slide_tolerance = float(cfg["slide_tolerance_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _selected(_items(ctx), cfg["structures"]):
        spacing = item.system_hole_spacing
        remainder = spacing % pitch if pitch else spacing
        deviation = min(remainder, abs(pitch - remainder)) if pitch else spacing
        rows.append(
            {
                "item": item.id,
                "spacing_mm": spacing,
                "offset_mm": item.system_hole_offset,
                "hinges": item.hinge_count,
            }
        )
        if deviation - TOL > tolerance:
            offenders.append(
                {"item": item.id, "issue": "系统孔孔距不是 32 mm 的整数倍", "spacing_mm": spacing, "pitch_mm": pitch}
            )
        if abs(item.system_hole_offset - offset) - TOL > tolerance:
            offenders.append(
                {"item": item.id, "issue": "系统孔边距不合格", "offset_mm": item.system_hole_offset, "required_mm": offset}
            )
        if abs(item.system_hole_diameter - diameter) - TOL > 0.2:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "系统孔孔径不合格",
                    "diameter_mm": item.system_hole_diameter,
                    "required_mm": diameter,
                }
            )
        required_hinges = hinges_low if item.door_height <= threshold_height else hinges_tall
        if item.door_height > 0 and item.hinge_count != required_hinges:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "铰链数量与门高不匹配",
                    "hinges": item.hinge_count,
                    "required": required_hinges,
                    "door_height_mm": round(item.door_height, 1),
                }
            )
        if item.drawer_count > 0 and abs(item.slide_length - item.drawer_depth) - TOL > slide_tolerance:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "滑轨长度与抽屉深度不匹配",
                    "slide_length_mm": item.slide_length,
                    "drawer_depth_mm": item.drawer_depth,
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处五金孔位不合格", measured, {"offenders": offenders})
    return _ok("32 mm 系统孔、铰链数与滑轨长度合格", measured)


def corner_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面与门板外露角倒圆：R ≥ 2 mm 且不超过板厚。"""
    min_radius = float(rule.threshold["min_radius_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        for part in item.parts:
            if not part.corner_treated:
                continue
            material = item.material_of(part.material_id)
            thickness = material.thickness if material is not None else 0.0
            rows.append({"item": item.id, "part": part.key, "radius_mm": item.corner_radius, "thickness_mm": thickness})
            if item.corner_radius + TOL < min_radius:
                offenders.append(
                    {"item": item.id, "part": part.key, "issue": "倒圆过小", "radius_mm": item.corner_radius, "min_mm": min_radius}
                )
            if item.corner_radius - TOL > thickness:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "倒圆超过板厚",
                        "radius_mm": item.corner_radius,
                        "thickness_mm": thickness,
                    }
                )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处外露角倒圆不合格", measured, {"offenders": offenders})
    return _ok("台面与门板外露角倒圆在 2 mm 与板厚之间", measured)


def lift_range(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """升降桌：行程 200–500 mm、最低 ≤ 700、最高 ≥ 1150、承重 ≥ 80 kg。"""
    cfg: Mapping[str, Any] = rule.threshold
    category = str(cfg["category"])
    stroke_band = cfg["stroke_mm"]
    min_height_max = float(cfg["min_height_max_mm"])
    max_height_min = float(cfg["max_height_min_mm"])
    min_load = float(cfg["min_load_kg"])
    speed_band = cfg["speed_mm_per_s"]
    stroke_tolerance = float(cfg["stroke_tolerance_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category != category:
            continue
        rows.append(
            {
                "item": item.id,
                "stroke_mm": item.lift_stroke,
                "min_mm": item.lift_min_height,
                "max_mm": item.lift_max_height,
                "load_kg": item.lift_load,
            }
        )
        if _out_of_band(item.lift_stroke, stroke_band):
            offenders.append(
                {"item": item.id, "issue": "升降行程不合格", "stroke_mm": item.lift_stroke, "band_mm": [float(v) for v in stroke_band]}
            )
        if item.lift_min_height - TOL > min_height_max:
            offenders.append(
                {"item": item.id, "issue": "最低高度过高", "min_height_mm": item.lift_min_height, "max_mm": min_height_max}
            )
        if item.lift_max_height + TOL < max_height_min:
            offenders.append(
                {"item": item.id, "issue": "最高高度不足", "max_height_mm": item.lift_max_height, "min_mm": max_height_min}
            )
        if item.lift_load + TOL < min_load:
            offenders.append({"item": item.id, "issue": "升降承重不足", "load_kg": item.lift_load, "min_kg": min_load})
        if _out_of_band(item.lift_speed, speed_band):
            offenders.append(
                {"item": item.id, "issue": "升降速度不合格", "speed_mm_per_s": item.lift_speed, "band": [float(v) for v in speed_band]}
            )
        span = item.lift_max_height - item.lift_min_height
        if abs(span - item.lift_stroke) - TOL > stroke_tolerance:
            offenders.append(
                {"item": item.id, "issue": "最高与最低高度差与行程不符", "span_mm": round(span, 2), "stroke_mm": item.lift_stroke}
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处升降参数不合格", measured, {"offenders": offenders})
    return _ok("升降行程、高度范围与承重合格", measured)


def steel_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """钢件板厚必须是 1.0/1.2/1.5/2.0 mm 的常备规格。"""
    allowed = [float(value) for value in rule.threshold["allowed_mm"]]
    offenders: list[dict[str, Any]] = []
    seen: list[float] = []
    for item in _items(ctx):
        for part in item.steel_parts:
            material = item.material_of(part.material_id)
            if material is None:
                continue
            thickness = material.thickness
            seen.append(thickness)
            if not any(abs(thickness - value) <= TOL for value in allowed):
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "钢件板厚不是常备规格",
                        "thickness_mm": thickness,
                        "allowed_mm": allowed,
                    }
                )
    measured = {"steel_thickness_mm": sorted(set(seen))}
    if offenders:
        return _bad(f"{len(offenders)} 处钢件板厚不合格", measured, {"offenders": offenders})
    return _ok("钢件板厚为 1.0/1.2/1.5/2.0 mm 的常备规格", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块板材/钢板部件都要放得进标准板（允许旋转 90°）。"""
    sheets = [(float(row[0]), float(row[1])) for row in rule.threshold["sheets"]]
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        for part in item.sheet_parts:
            fits = any(
                (part.length <= length + TOL and part.width <= width + TOL)
                or (part.length <= width + TOL and part.width <= length + TOL)
                for length, width in sheets
            )
            if not fits:
                offenders.append(
                    {"item": item.id, "part": part.key, "issue": "部件放不进标准板", "size_mm": [part.length, part.width]}
                )
    measured = {"sheets_mm": [list(row) for row in sheets]}
    if offenders:
        return _bad(f"{len(offenders)} 块部件放不进标准板", measured, {"offenders": offenders})
    return _ok("全部板材与钢件部件都能排进 2440×1220 标准板", measured)


def edge_band_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    band = rule.threshold["thickness_mm"]
    thickness = float(ctx.design["process"]["edge_band_thickness_mm"])
    measured = {"edge_band_thickness_mm": thickness, "band_mm": [float(v) for v in band]}
    if _out_of_band(thickness, band):
        return _bad(
            f"封边条厚度 {thickness:g} mm 超出 [{float(band[0]):g}, {float(band[1]):g}] 范围", measured
        )
    return _ok("封边条厚度在 0.4–3.0 mm 内", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if _out_of_band(spacing, (low, high)):
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


RULE_EVALUATORS = {
    "DESK_HEIGHT": desk_height,
    "KNEE_CLEARANCE": knee_clearance,
    "CABLE_MANAGEMENT": cable_management,
    "SCREEN_MODULE": screen_module,
    "CABINET_LOAD": cabinet_load,
    "ANTI_TIP": anti_tip,
    "FIRE_RATING": fire_rating,
    "HARDWARE_HOLE": hardware_hole,
    "CORNER_RADIUS": corner_radius,
    "LIFT_RANGE": lift_range,
    "STEEL_THICKNESS": steel_thickness,
    "SHEET_FIT": sheet_fit,
    "EDGE_BAND_SPEC": edge_band_spec,
    "SHEET_SPACING_RANGE": sheet_spacing,
}
