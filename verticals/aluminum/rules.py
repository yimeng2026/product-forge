"""铝型材/门窗可加工性规则的评估器。"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import (
    E_GLASS_MPA,
    E_PROFILE_MPA,
    Item,
)

TOL = 1e-6


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _out_of_band(value: float, low: float, high: float) -> bool:
    return value + TOL < low or value - TOL > high


def _mu_z(table: Sequence[Mapping[str, Any]], height_m: float) -> float:
    for row in table:
        if height_m <= float(row["max_height_m"]) + TOL:
            return float(row["mu_z"])
    return float(table[-1]["mu_z"])


def profile_wall_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """壁厚必须落在系列规格表内，且每米重量与规格表一致。"""
    cfg: Mapping[str, Any] = rule.threshold
    series_table: Mapping[str, Any] = cfg["series"]
    weights: Mapping[str, Any] = cfg.get("weight_table", {})
    min_wall = float(cfg["min_wall_thickness_mm"])
    tolerance = float(cfg.get("weight_tolerance_ratio", 0.03))
    offenders: list[dict[str, Any]] = []
    seen: dict[str, list[float]] = {}
    for item in _items(ctx):
        profile = item.profile
        seen.setdefault(profile.series, []).append(profile.wall_thickness)
        allowed = [float(value) for value in series_table.get(profile.series, [])]
        if not allowed:
            offenders.append({"item": item.id, "issue": "系列未定义壁厚窗口", "series": profile.series})
            continue
        if not any(abs(profile.wall_thickness - value) <= TOL for value in allowed):
            offenders.append(
                {"item": item.id, "series": profile.series, "wall_thickness_mm": profile.wall_thickness, "allowed_mm": allowed}
            )
        if profile.wall_thickness + TOL < min_wall:
            offenders.append({"item": item.id, "issue": "壁厚低于下限", "wall_thickness_mm": profile.wall_thickness, "min_mm": min_wall})
        expected = None
        for key, value in weights.get(profile.series, {}).items():
            if abs(float(key) - profile.wall_thickness) <= TOL:
                expected = float(value)
                break
        if expected is not None:
            expected_value = float(expected)
            if abs(profile.weight_per_m - expected_value) > max(expected_value * tolerance, 0.01) + TOL:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "每米重量与规格表不一致",
                        "weight_per_m_kg": profile.weight_per_m,
                        "expected_kg": expected_value,
                    }
                )
    measured = {key: sorted(set(values)) for key, values in seen.items()}
    if offenders:
        return _bad(f"{len(offenders)} 处型材壁厚或每米重量不合格", measured, {"offenders": offenders})
    return _ok("型材壁厚与每米重量符合系列规格表", measured)


def wind_pressure(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """抗风压：按 βgz·μsl·μz·w0 算 wk，复核型材与玻璃挠度 ≤ L/175。"""
    cfg: Mapping[str, Any] = rule.threshold
    wind = ctx.design["wind"]
    height = float(wind["height_m"])
    basic = float(wind["basic_wind_pressure_kn_m2"])
    mu_z = _mu_z(cfg["mu_z_table"], height)
    wk = float(cfg["importance_factor"]) * float(cfg["shape_coefficient"]) * mu_z * basic
    ratio = float(cfg["deflection_ratio"])
    e_profile = float(cfg.get("E_profile_mpa", E_PROFILE_MPA))
    e_glass = float(cfg.get("E_glass_mpa", E_GLASS_MPA))
    offenders: list[dict[str, Any]] = []
    worst_ratio = 0.0
    for item in _items(ctx):
        if not item.panes or item.cell_width <= 0:
            continue
        inertia = item.profile.inertia
        vertical_span = item.frame_height
        vertical_width = max(item.frame_width / 2.0, item.cell_width)
        horizontal_span = item.frame_width
        horizontal_width = max(item.frame_height / 2.0, item.cell_height)
        vertical = 5.0 * (wk / 1000.0) * vertical_width * vertical_span**4 / (384.0 * e_profile * inertia)
        horizontal = 5.0 * (wk / 1000.0) * horizontal_width * horizontal_span**4 / (384.0 * e_profile * inertia)
        for span, value, direction in (
            (vertical_span, vertical, "竖料"),
            (horizontal_span, horizontal, "横料"),
        ):
            limit = span / ratio
            utilisation = value / limit if limit else math.inf
            worst_ratio = max(worst_ratio, utilisation)
            if value - TOL > limit:
                offenders.append(
                    {
                        "item": item.id,
                        "part": direction,
                        "issue": "型材挠度超限",
                        "deflection_mm": round(value, 3),
                        "limit_mm": round(limit, 3),
                    }
                )
        for pane in item.panes:
            span = min(pane.width, pane.height)
            pane_inertia = 1000.0 * pane.pane_thickness**3 / 12.0
            value = 5.0 * (wk / 1000.0) * span**4 / (384.0 * e_glass * pane_inertia)
            limit = span / ratio
            utilisation = value / limit if limit else math.inf
            worst_ratio = max(worst_ratio, utilisation)
            if value - TOL > limit:
                offenders.append(
                    {
                        "item": item.id,
                        "pane": pane.id,
                        "issue": "玻璃挠度超限",
                        "deflection_mm": round(value, 3),
                        "limit_mm": round(limit, 3),
                    }
                )
    measured = {"wk_kpa": round(wk, 4), "mu_z": mu_z, "max_utilisation": round(worst_ratio, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 处抗风压挠度超限", measured, {"offenders": offenders[:20]})
    return _ok("型材与玻璃挠度均不超过 L/175", measured)


def water_tightness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    cfg: Mapping[str, Any] = rule.threshold
    table: Mapping[str, Any] = cfg["by_category"]
    default = int(cfg.get("default_min_grade", 3))
    minimum = int(cfg.get("min_grade", 1))
    maximum = int(cfg.get("max_grade", 6))
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category == "sill_board":
            continue
        required = int(table.get(item.category, default))
        if item.water_grade < required or item.water_grade < minimum or item.water_grade > maximum:
            offenders.append(
                {
                    "item": item.id,
                    "category": item.category,
                    "water_tightness_grade": item.water_grade,
                    "required_min": required,
                }
            )
    measured = {"checked": sum(1 for item in _items(ctx) if item.category != "sill_board")}
    if offenders:
        return _bad(f"{len(offenders)} 处水密等级不足", measured, {"offenders": offenders})
    return _ok("水密等级满足品类下限", measured)


def air_tightness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    cfg: Mapping[str, Any] = rule.threshold
    table: Mapping[str, Any] = cfg["by_category"]
    default = int(cfg.get("default_min_grade", 5))
    minimum = int(cfg.get("min_grade", 1))
    maximum = int(cfg.get("max_grade", 8))
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category == "sill_board":
            continue
        required = int(table.get(item.category, default))
        if item.air_grade < required or item.air_grade < minimum or item.air_grade > maximum:
            offenders.append(
                {"item": item.id, "category": item.category, "air_tightness_grade": item.air_grade, "required_min": required}
            )
    measured = {"checked": sum(1 for item in _items(ctx) if item.category != "sill_board")}
    if offenders:
        return _bad(f"{len(offenders)} 处气密等级不足", measured, {"offenders": offenders})
    return _ok("气密等级满足品类下限", measured)


def glass_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """玻璃厚度：t ≥ 系数·√(wk·A/除数)，且不小于 5/6/8 mm 面积窗口。"""
    cfg: Mapping[str, Any] = rule.threshold
    coefficient = float(cfg["coefficient"])
    divisor = float(cfg["divisor"])
    bands: Sequence[Mapping[str, Any]] = cfg["bands"]
    offenders: list[dict[str, Any]] = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        if not item.panes:
            continue
        wk = item.wind_pressure_kpa
        for pane in item.panes:
            checked += 1
            area = pane.area_m2
            band = next((row for row in bands if area <= float(row["max_area_m2"]) + TOL), bands[-1])
            window = float(band["min_thickness_mm"])
            calculated = coefficient * math.sqrt(max(wk, 0.0) * area / divisor)
            required = max(window, math.ceil(calculated * 10.0 - 1e-9) / 10.0)
            worst = max(worst, required)
            if pane.pane_thickness + TOL < required:
                offenders.append(
                    {
                        "item": item.id,
                        "pane": pane.id,
                        "area_m2": round(area, 3),
                        "pane_thickness_mm": pane.pane_thickness,
                        "required_mm": round(required, 2),
                    }
                )
    measured = {"panes_checked": checked, "max_required_mm": round(worst, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 块玻璃厚度不足", measured, {"offenders": offenders[:20]})
    return _ok("玻璃厚度满足风载与面积窗口", measured)


def glass_safety(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    cfg: Mapping[str, Any] = rule.threshold
    tempered_area = float(cfg["tempered_over_area_m2"])
    floor_sill = float(cfg["floor_level_sill_mm"])
    safety_categories = {str(value) for value in cfg["safety_categories"]}
    safety_types = {str(value) for value in cfg["safety_types"]}
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.glass is None:
            continue
        floor_level = item.category in safety_categories or item.sill_height <= floor_sill + TOL
        if floor_level and item.glass.glass_type not in safety_types:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "落地/门玻璃未钢化或夹胶",
                    "glass_type": item.glass.glass_type,
                    "sill_height_mm": item.sill_height,
                }
            )
        for pane in item.panes:
            if pane.area_m2 - TOL > tempered_area and item.glass.glass_type != "tempered":
                offenders.append(
                    {
                        "item": item.id,
                        "pane": pane.id,
                        "issue": "单块面积超过 1.5 m² 未钢化",
                        "area_m2": round(pane.area_m2, 3),
                        "glass_type": item.glass.glass_type,
                    }
                )
    measured = {"checked": sum(1 for item in _items(ctx) if item.glass is not None)}
    if offenders:
        return _bad(f"{len(offenders)} 处玻璃安全配置不合格", measured, {"offenders": offenders[:20]})
    return _ok("落地窗、门与大面积玻璃均满足钢化/夹胶要求", measured)


def sash_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    table: Mapping[str, Any] = rule.threshold["by_category"]
    offenders: list[dict[str, Any]] = []
    checked = 0
    for item in _items(ctx):
        if item.category == "sill_board" or item.sash_count <= 0:
            continue
        limits = table.get(item.category)
        if not limits:
            continue
        checked += 1
        max_width = float(limits["max_width_mm"])
        max_height = float(limits["max_height_mm"])
        if item.sash_width - TOL > max_width:
            offenders.append({"item": item.id, "issue": "开启扇过宽", "width_mm": item.sash_width, "limit_mm": max_width})
        if item.sash_height - TOL > max_height:
            offenders.append({"item": item.id, "issue": "开启扇过高", "height_mm": item.sash_height, "limit_mm": max_height})
    measured = {"checked": checked}
    if offenders:
        return _bad(f"{len(offenders)} 处开启扇尺寸超限", measured, {"offenders": offenders})
    return _ok("开启扇宽高均在品类限值内", measured)


def hardware_config(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    cfg: Mapping[str, Any] = rule.threshold
    per_sash: Mapping[str, Any] = cfg["per_sash"]
    louver_pitch = float(cfg.get("louver_pitch_mm", 100.0))
    bracket_per_pane = int(cfg.get("bracket_per_pane", 4))
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category == "sill_board":
            continue
        required: dict[str, int] = {}
        sashes = max(item.sash_count, 1)
        if item.category == "curtain_wall":
            required["bracket"] = bracket_per_pane * max(item.pane_count, 1)
        else:
            for kind, value in per_sash.get(item.category, {}).items():
                required[str(kind)] = int(value) * sashes
            if item.category == "louver_window":
                blades = max(1, math.ceil(item.sash_height / louver_pitch - 1e-9)) * sashes
                required["louver_blade"] = max(required.get("louver_blade", 0), blades)
                required["pull_rod"] = max(required.get("pull_rod", 0), sashes)
        if not required:
            continue
        actual = {row.kind: row.quantity for row in item.hardware}
        for kind, minimum in required.items():
            if actual.get(kind, 0) < minimum:
                offenders.append({"item": item.id, "kind": kind, "quantity": actual.get(kind, 0), "required": minimum})
    measured = {"checked": sum(1 for item in _items(ctx) if item.category != "sill_board")}
    if offenders:
        return _bad(f"{len(offenders)} 处五金配置不足", measured, {"offenders": offenders})
    return _ok("执手、铰链、滑轮、锁具、传动器等五金配置满足开启方式", measured)


def corner_crimp(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    per_frame = int(rule.threshold["cleats_per_frame"])
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        required = per_frame * item.mitered_frames
        if item.corner_cleats < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "组角角码不足",
                    "corner_cleats": item.corner_cleats,
                    "required": required,
                    "mitered_frames": item.mitered_frames,
                }
            )
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处组角角码不足", measured, {"offenders": offenders})
    return _ok("每个 45° 组角均配一个角码", measured)


def drainage(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    cfg: Mapping[str, Any] = rule.threshold
    min_holes = int(cfg["min_holes_per_sash"])
    max_spacing = float(cfg["max_spacing_mm"])
    low, high = (float(cfg["hole_diameter_mm"][0]), float(cfg["hole_diameter_mm"][1]))
    offenders: list[dict[str, Any]] = []
    worst_spacing = 0.0
    for item in _items(ctx):
        if item.drain_units <= 0:
            continue
        required = max(min_holes, math.ceil(item.drain_unit_width / max_spacing - 1e-9) + 1)
        spacing = item.drain_unit_width / (item.drain_holes_per_unit - 1) if item.drain_holes_per_unit > 1 else math.inf
        if item.drain_holes_per_unit > 1:
            worst_spacing = max(worst_spacing, spacing)
        if item.drain_holes_per_unit < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "排水孔数量不足",
                    "holes_per_sash": item.drain_holes_per_unit,
                    "required": required,
                }
            )
        if spacing - TOL > max_spacing:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "排水孔间距过大",
                    "spacing_mm": None if math.isinf(spacing) else round(spacing, 2),
                    "limit_mm": max_spacing,
                }
            )
        if _out_of_band(item.drain_hole_diameter, low, high):
            offenders.append(
                {
                    "item": item.id,
                    "issue": "排水孔孔径超范围",
                    "diameter_mm": item.drain_hole_diameter,
                    "range_mm": [low, high],
                }
            )
    measured = {"max_spacing_mm": round(worst_spacing, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 处排水孔不合格", measured, {"offenders": offenders})
    return _ok("排水孔数量、间距与孔径合格", measured)


def mullion_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    cfg: Mapping[str, Any] = rule.threshold
    categories = {str(value) for value in cfg["categories"]}
    max_mullion = float(cfg["max_mullion_spacing_mm"])
    max_transom = float(cfg["max_transom_spacing_mm"])
    min_glue = float(cfg["min_glue_width_mm"])
    offenders: list[dict[str, Any]] = []
    checked = 0
    for item in _items(ctx):
        if item.category not in categories:
            continue
        checked += 1
        if item.mullion_spacing - TOL > max_mullion:
            offenders.append(
                {"item": item.id, "issue": "立柱间距过大", "spacing_mm": item.mullion_spacing, "limit_mm": max_mullion}
            )
        if item.transom_spacing - TOL > max_transom:
            offenders.append(
                {"item": item.id, "issue": "横梁间距过大", "spacing_mm": item.transom_spacing, "limit_mm": max_transom}
            )
        if item.structural_glue_width + TOL < min_glue:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "结构胶宽度不足",
                    "glue_width_mm": item.structural_glue_width,
                    "min_mm": min_glue,
                }
            )
    measured = {"checked": checked}
    if offenders:
        return _bad(f"{len(offenders)} 处幕墙立柱/横梁或结构胶不合格", measured, {"offenders": offenders})
    return _ok("幕墙立柱与横梁间距、结构胶宽度合格", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    sheets = [(float(row[0]), float(row[1])) for row in rule.threshold["sheets"]]
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        for part_id, length, width in [
            *((pane.id, pane.width, pane.height) for pane in item.panes),
            *((panel.id, panel.length, panel.width) for panel in item.panels),
        ]:
            fits = any(
                (length <= sheet_length + TOL and width <= sheet_width + TOL)
                or (length <= sheet_width + TOL and width <= sheet_length + TOL)
                for sheet_length, sheet_width in sheets
            )
            if not fits:
                offenders.append(
                    {"item": item.id, "part": part_id, "issue": "放不进标准板材", "size_mm": [round(length, 1), round(width, 1)]}
                )
    measured = {"sheets_mm": [list(row) for row in sheets]}
    if offenders:
        return _bad(f"{len(offenders)} 块玻璃或窗台板放不进标准板材", measured, {"offenders": offenders[:20]})
    return _ok("全部玻璃与窗台板都能排进 2440×1220 或 3210×2250 板材", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if _out_of_band(spacing, low, high):
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


def saw_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["saw_kerf_mm"])
    measured = {"saw_kerf_mm": kerf, "range_mm": [low, high]}
    if _out_of_band(kerf, low, high):
        return _bad(f"锯缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("锯缝在设备范围内", measured)


RULE_EVALUATORS = {
    "PROFILE_WALL_THICKNESS": profile_wall_thickness,
    "WIND_PRESSURE": wind_pressure,
    "WATER_TIGHTNESS": water_tightness,
    "AIR_TIGHTNESS": air_tightness,
    "GLASS_THICKNESS": glass_thickness,
    "GLASS_SAFETY": glass_safety,
    "SASH_SIZE": sash_size,
    "HARDWARE_CONFIG": hardware_config,
    "CORNER_CRIMP": corner_crimp,
    "DRAINAGE": drainage,
    "MULLION_SPACING": mullion_spacing,
    "SHEET_FIT": sheet_fit,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "SAW_KERF_RANGE": saw_kerf,
}
