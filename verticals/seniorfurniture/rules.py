"""养老家具可加工性与适老安全规则的评估器。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import ALUMINUM_E, Item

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


def _capacity(table: Mapping[str, Any], kind: str, thickness: float) -> float:
    row = table.get(kind) or {}
    for key, value in row.items():
        if abs(float(key) - float(thickness)) <= TOL:
            return float(value)
    return 0.0


def corner_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """外露角圆角 R ≥ 10 mm 且不超过板厚；台面前缘 R ≥ 15 mm。"""
    cfg: Mapping[str, Any] = rule.threshold
    min_radius = float(cfg["min_radius_mm"])
    min_front = float(cfg["min_front_radius_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        for part in item.parts:
            if not part.exposed:
                continue
            material = item.material_of(part.material_id)
            thickness = material.thickness if material is not None else 0.0
            rows.append(
                {
                    "item": item.id,
                    "part": part.key,
                    "radius_mm": round(item.corner_radius, 2),
                    "thickness_mm": round(thickness, 2),
                }
            )
            if item.corner_radius + TOL < min_radius:
                offenders.append(
                    {"item": item.id, "part": part.key, "issue": "圆角过小", "radius_mm": item.corner_radius, "min_mm": min_radius}
                )
            if item.corner_radius - TOL > thickness:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "圆角超过板厚",
                        "radius_mm": item.corner_radius,
                        "thickness_mm": thickness,
                    }
                )
        if item.part("worktop") is not None and item.top_front_radius + TOL < min_front:
            offenders.append(
                {
                    "item": item.id,
                    "part": "worktop",
                    "issue": "台面前缘圆角不足",
                    "front_radius_mm": item.top_front_radius,
                    "min_mm": min_front,
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处圆角不合格", measured, {"offenders": offenders})
    return _ok("外露角圆角在 10 mm 与板厚之间，台面前缘圆角不小于 15 mm", measured)


def handrail_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """扶手高度、直径、离墙间隙、连续性与握持净空；涉水与扶手柜品类必须配扶手。"""
    cfg: Mapping[str, Any] = rule.threshold
    required = {str(value) for value in cfg["required_categories"]}
    height_band = cfg["height_mm"]
    diameter_band = cfg["diameter_mm"]
    gap_band = cfg["wall_gap_mm"]
    min_grip = float(cfg["min_grip_clearance_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        rail = item.handrail
        if rail is None:
            if item.category in required:
                offenders.append({"item": item.id, "issue": "该品类必须配扶手", "category": item.category})
            continue
        rows.append(
            {
                "item": item.id,
                "height_mm": round(rail.height, 1),
                "diameter_mm": round(rail.diameter, 1),
                "wall_gap_mm": round(rail.wall_gap, 1),
                "continuous": rail.continuous,
                "grip_clearance_mm": round(rail.height - item.height, 1),
            }
        )
        if _out_of_band(rail.height, height_band):
            offenders.append(
                {"item": item.id, "issue": "扶手高度不合格", "height_mm": rail.height, "band_mm": [float(v) for v in height_band]}
            )
        if _out_of_band(rail.diameter, diameter_band):
            offenders.append(
                {"item": item.id, "issue": "扶手直径不合格", "diameter_mm": rail.diameter, "band_mm": [float(v) for v in diameter_band]}
            )
        if _out_of_band(rail.wall_gap, gap_band):
            offenders.append(
                {"item": item.id, "issue": "离墙间隙不合格", "wall_gap_mm": rail.wall_gap, "band_mm": [float(v) for v in gap_band]}
            )
        if not rail.continuous:
            offenders.append({"item": item.id, "issue": "扶手不连续，存在断开"})
        if rail.height - item.height + TOL < min_grip:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "扶手与台面的握持净空不足",
                    "clearance_mm": round(rail.height - item.height, 2),
                    "min_mm": min_grip,
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处扶手规格不合格", measured, {"offenders": offenders})
    return _ok("扶手高度、直径、离墙间隙与连续性合格", measured)


def handrail_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """扶手承载 ≥ 1.0 kN，且 100 kg 集中力下的简支梁挠度不超过 L/200。"""
    cfg: Mapping[str, Any] = rule.threshold
    min_rated = float(cfg["min_rated_load_kn"])
    load = float(cfg["point_load_n"])
    divisor = float(cfg["deflection_divisor"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        rail = item.handrail
        if rail is None:
            continue
        deflection = load * rail.span**3 / (48.0 * ALUMINUM_E * rail.inertia_mm4)
        limit = rail.span / divisor
        rows.append(
            {
                "item": item.id,
                "span_mm": round(rail.span, 1),
                "rated_load_kn": round(rail.rated_load_kn, 3),
                "deflection_mm": round(deflection, 3),
                "limit_mm": round(limit, 3),
                "allowable_load_kn": round(rail.allowable_load_kn, 3),
            }
        )
        if rail.rated_load_kn + TOL < min_rated:
            offenders.append(
                {"item": item.id, "issue": "额定承载不足", "rated_load_kn": rail.rated_load_kn, "min_kn": min_rated}
            )
        if deflection - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "挠度超限",
                    "deflection_mm": round(deflection, 3),
                    "limit_mm": round(limit, 3),
                    "span_mm": round(rail.span, 1),
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处扶手承载不合格", measured, {"offenders": offenders})
    return _ok("扶手额定承载与 100 kg 集中力下的挠度合格", measured)


def worktop_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面高度落在品类窗口内；餐桌还要保证轮椅可接近的桌下净高。"""
    cfg: Mapping[str, Any] = rule.threshold
    bands: Mapping[str, Any] = cfg["bands"]
    knee_categories = {str(value) for value in cfg["knee_categories"]}
    min_knee = float(cfg["min_knee_clearance_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        band = bands.get(item.category)
        if band is not None:
            rows.append({"item": item.id, "category": item.category, "worktop_height_mm": round(item.worktop_height, 1)})
            if _out_of_band(item.worktop_height, band):
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "台面高度超出品类窗口",
                        "worktop_height_mm": item.worktop_height,
                        "band_mm": [float(v) for v in band],
                    }
                )
        if item.category in knee_categories and item.knee_clearance + TOL < min_knee:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "桌下净高不足，轮椅无法接近",
                    "knee_clearance_mm": round(item.knee_clearance, 2),
                    "min_mm": min_knee,
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处台面高度不合格", measured, {"offenders": offenders})
    return _ok("台面高度落在品类窗口内，餐桌净高满足轮椅接近", measured)


def anti_pinch(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """门缝取 3–5 mm 或 ≥ 25 mm；抽屉与柜体间隙不得落入 8–25 mm 危险区。"""
    cfg: Mapping[str, Any] = rule.threshold
    safe_band = cfg["safe_door_gap_mm"]
    wide_min = float(cfg["wide_door_gap_min_mm"])
    danger_band = cfg["danger_drawer_gap_mm"]
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.door_count > 0:
            gap = item.door_gap
            rows.append({"item": item.id, "kind": "door", "gap_mm": round(gap, 2)})
            safe = (gap + TOL >= float(safe_band[0]) and gap - TOL <= float(safe_band[1])) or gap + TOL >= wide_min
            if not safe:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "门缝落在手指防夹危险区",
                        "door_gap_mm": gap,
                        "safe_band_mm": [float(v) for v in safe_band],
                        "wide_min_mm": wide_min,
                    }
                )
        if item.drawer_count > 0:
            gap = item.drawer_gap
            rows.append({"item": item.id, "kind": "drawer", "gap_mm": round(gap, 2)})
            if gap + TOL >= float(danger_band[0]) and gap - TOL <= float(danger_band[1]):
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "抽屉与柜体间隙落在危险区",
                        "drawer_gap_mm": gap,
                        "danger_band_mm": [float(v) for v in danger_band],
                    }
                )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处防夹间隙不合格", measured, {"offenders": offenders})
    return _ok("门缝与抽屉间隙均避开手指防夹危险区", measured)


def easy_clean(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """踢脚内缩 ≥ 30 mm 或离地 ≥ 100 mm；台面必须一体成型、无接缝。"""
    cfg: Mapping[str, Any] = rule.threshold
    min_recess = float(cfg["min_plinth_recess_mm"])
    min_clearance = float(cfg["min_floor_clearance_mm"])
    max_joints = int(cfg["max_top_joints"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.structure == "carcass":
            rows.append(
                {
                    "item": item.id,
                    "plinth_recess_mm": round(item.plinth_recess, 1),
                    "floor_clearance_mm": round(item.floor_clearance, 1),
                }
            )
            if item.floor_clearance > 0:
                if item.floor_clearance + TOL < min_clearance:
                    offenders.append(
                        {
                            "item": item.id,
                            "issue": "离地高度不足，清洁工具伸不进去",
                            "floor_clearance_mm": item.floor_clearance,
                            "min_mm": min_clearance,
                        }
                    )
            elif item.plinth_recess + TOL < min_recess:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "踢脚内缩不足",
                        "plinth_recess_mm": item.plinth_recess,
                        "min_mm": min_recess,
                    }
                )
        if item.part("worktop") is not None:
            rows.append({"item": item.id, "top_joint_count": item.top_joint_count})
            if item.top_joint_count > max_joints:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "台面存在接缝，积水与污垢会渗入",
                        "top_joint_count": item.top_joint_count,
                        "max": max_joints,
                    }
                )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处易清洁要求不合格", measured, {"offenders": offenders})
    return _ok("踢脚内缩或离地高度满足清洁要求，台面无接缝", measured)


def cabinet_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """层板承载按材料与板厚查表，整柜承载 = 层数 × 单层；标称层载不得超过单层承载。"""
    cfg: Mapping[str, Any] = rule.threshold
    table: Mapping[str, Any] = cfg["capacity_by_kind"]
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.structure != "carcass" or item.shelf_count <= 0:
            continue
        capacity = _capacity(table, item.material.kind, item.thickness)
        rows.append(
            {
                "item": item.id,
                "kind": item.material.kind,
                "thickness_mm": item.thickness,
                "capacity_kg": capacity,
                "shelves": item.shelf_count,
                "cabinet_capacity_kg": round(item.shelf_count * capacity, 2),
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


def handle_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """有门或抽屉的单件必须用 D 形大拉手，长度不小于 120 mm。"""
    cfg: Mapping[str, Any] = rule.threshold
    required_type = str(cfg["required_type"])
    min_length = float(cfg["min_length_mm"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.door_count + item.drawer_count <= 0:
            continue
        rows.append({"item": item.id, "handle_type": item.handle_type, "length_mm": round(item.handle_length, 1)})
        if item.handle_type != required_type:
            offenders.append(
                {"item": item.id, "issue": "拉手形式不合格", "handle_type": item.handle_type, "required": required_type}
            )
        if item.handle_length + TOL < min_length:
            offenders.append(
                {"item": item.id, "issue": "拉手长度不足", "handle_length_mm": item.handle_length, "min_mm": min_length}
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处拉手不合格", measured, {"offenders": offenders})
    return _ok("拉手均为 D 形大拉手且长度不小于 120 mm", measured)


def opening_force(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """开门力不得超过 22 N。"""
    max_force = float(rule.threshold["max_force_n"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.door_count + item.drawer_count <= 0:
            continue
        rows.append({"item": item.id, "opening_force_n": round(item.opening_force, 2)})
        if item.opening_force - TOL > max_force:
            offenders.append(
                {"item": item.id, "issue": "开门力过大", "opening_force_n": item.opening_force, "max_n": max_force}
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处开门力不合格", measured, {"offenders": offenders})
    return _ok("开门力不超过 22 N", measured)


def door_hinge(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """铰链数按门高分档：≤900 mm 两铰、>900 mm 三铰。"""
    cfg: Mapping[str, Any] = rule.threshold
    tall = float(cfg["tall_door_mm"])
    low_count = int(cfg["hinges_low"])
    tall_count = int(cfg["hinges_tall"])
    offenders: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.door_count <= 0:
            continue
        required = low_count if item.door_height <= tall + TOL else tall_count
        rows.append(
            {
                "item": item.id,
                "door_height_mm": round(item.door_height, 1),
                "hinges": item.hinge_count,
                "required": required,
            }
        )
        if item.hinge_count != required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "铰链数量与门高不匹配",
                    "hinges": item.hinge_count,
                    "required": required,
                    "door_height_mm": round(item.door_height, 1),
                }
            )
    measured = {"rows": rows}
    if offenders:
        return _bad(f"{len(offenders)} 处铰链数量不合格", measured, {"offenders": offenders})
    return _ok("铰链数量与门高匹配", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块板材与人造石部件都要放得进 2440×1220 标准板（允许旋转 90°）。"""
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
    return _ok("全部板材与人造石部件都能排进 2440×1220 标准板", measured)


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


def saw_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["saw_kerf_mm"])
    measured = {"saw_kerf_mm": kerf, "range_mm": [low, high]}
    if _out_of_band(kerf, (low, high)):
        return _bad(f"锯缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("锯缝在设备范围内", measured)


RULE_EVALUATORS = {
    "CORNER_RADIUS": corner_radius,
    "HANDRAIL_SPEC": handrail_spec,
    "HANDRAIL_LOAD": handrail_load,
    "WORKTOP_HEIGHT": worktop_height,
    "ANTI_PINCH": anti_pinch,
    "EASY_CLEAN": easy_clean,
    "CABINET_LOAD": cabinet_load,
    "HANDLE_SPEC": handle_spec,
    "OPENING_FORCE": opening_force,
    "DOOR_HINGE": door_hinge,
    "SHEET_FIT": sheet_fit,
    "EDGE_BAND_SPEC": edge_band_spec,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "SAW_KERF_RANGE": saw_kerf,
}
