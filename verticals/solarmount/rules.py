"""光伏支架可制造性与结构校核规则的评估器。

每条规则只回答一个问题：荷载是否算对、横梁应力/挠度是否合格、立柱是否稳定、镀锌层
是否够厚、螺栓孔边距与间距是否足够、基础体积与埋深是否满足抗倾覆、排间距与基础间距
是否合理、板厚是否在窗口内、板件是否放得进标准板、排版间距是否在工艺窗口内。
"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import (
    CATEGORY_SPEC,
    CONCRETE_GRADES,
    MIN_FOUNDATION_DEPTH_MM,
    STEEL_KINDS,
    Item,
    hole_center_margin,
    load_case,
    min_hole_pitch,
    section_of,
)

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def wind_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """校核基本风压、高度系数与计算风压 wk = 1.6 × 1.3 × μz × w0。"""
    table: Mapping[str, float] = rule.threshold
    loads = load_case(ctx.design)
    offenders = []
    if loads.basic_wind_kpa + TOL < float(table["basic_wind_min_kpa"]) or loads.basic_wind_kpa - TOL > float(
        table["basic_wind_max_kpa"]
    ):
        offenders.append(
            {"issue": "基本风压超出地区范围", "basic_wind_kpa": loads.basic_wind_kpa, "range_kpa": [table["basic_wind_min_kpa"], table["basic_wind_max_kpa"]]}
        )
    if loads.height_coefficient + TOL < float(table["height_coefficient_min"]) or loads.height_coefficient - TOL > float(
        table["height_coefficient_max"]
    ):
        offenders.append(
            {"issue": "高度系数超出范围", "height_coefficient": loads.height_coefficient, "range": [table["height_coefficient_min"], table["height_coefficient_max"]]}
        )
    if loads.wind_kpa - TOL > float(table["max_wind_kpa"]):
        offenders.append({"issue": "计算风压过大", "wind_kpa": round(loads.wind_kpa, 3), "limit_kpa": table["max_wind_kpa"]})
    measured = {
        "basic_wind_kpa": loads.basic_wind_kpa,
        "height_coefficient": loads.height_coefficient,
        "wind_kpa": round(loads.wind_kpa, 3),
    }
    if offenders:
        return _bad(f"{len(offenders)} 处风荷载参数不合格", measured, {"offenders": offenders})
    return _ok("风荷载按 wk = 1.6 × 1.3 × μz × w0 计算且在地区范围内", measured)


def snow_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """校核基本雪压、积雪分布系数与雪载 sk = μr × s0。"""
    table: Mapping[str, float] = rule.threshold
    loads = load_case(ctx.design)
    offenders = []
    if loads.snow_kpa + TOL < float(table["snow_min_kpa"]) or loads.snow_kpa - TOL > float(table["snow_max_kpa"]):
        offenders.append(
            {"issue": "基本雪压超出地区范围", "snow_kpa": loads.snow_kpa, "range_kpa": [table["snow_min_kpa"], table["snow_max_kpa"]]}
        )
    if loads.snow_factor + TOL < float(table["factor_min"]) or loads.snow_factor - TOL > float(table["factor_max"]):
        offenders.append({"issue": "积雪分布系数超出范围", "snow_factor": loads.snow_factor})
    if loads.snow_load_kpa - TOL > float(table["max_snow_kpa"]):
        offenders.append({"issue": "雪载过大", "snow_load_kpa": round(loads.snow_load_kpa, 3), "limit_kpa": table["max_snow_kpa"]})
    measured = {"snow_kpa": loads.snow_kpa, "snow_factor": loads.snow_factor, "snow_load_kpa": round(loads.snow_load_kpa, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 处雪荷载参数不合格", measured, {"offenders": offenders})
    return _ok("雪载按 sk = μr × s0 计算且在地区范围内", measured)


def beam_stress(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """横梁弯曲应力 σ = M/W 不得大于强度设计值 f。"""
    limit = float(rule.threshold["utilisation_limit"])
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        section = item.beam_section
        if section is None:
            continue
        checked += 1
        strength = item.material.strength_mpa
        utilisation = item.beam_stress / strength if strength else math.inf
        worst = max(worst, utilisation)
        if utilisation - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "横梁弯曲应力超限",
                    "stress_mpa": round(item.beam_stress, 1),
                    "strength_mpa": strength,
                    "section": section.key,
                    "moment_knm": round(item.beam_moment, 3),
                }
            )
    measured = {"beam_items": checked, "max_utilisation": round(worst, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 根横梁弯曲应力超限", measured, {"offenders": offenders})
    return _ok("横梁弯曲应力 σ = M/W 不超过强度设计值", measured)


def beam_deflection(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """横梁挠度 δ = 5qL⁴/(384EI) 不超过 L/200（车棚与跟踪支架 L/250）。"""
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        section = item.beam_section
        if section is None:
            continue
        checked += 1
        denominator = int(CATEGORY_SPEC[item.category]["deflection"])
        allowed = item.span / denominator
        ratio = item.beam_deflection / allowed if allowed else math.inf
        worst = max(worst, ratio)
        if item.beam_deflection - TOL > allowed:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "横梁挠度超限",
                    "deflection_mm": round(item.beam_deflection, 2),
                    "allowed_mm": round(allowed, 2),
                    "limit": f"L/{denominator}",
                    "section": section.key,
                }
            )
    measured = {"beam_items": checked, "max_utilisation": round(worst, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 根横梁挠度超限", measured, {"offenders": offenders})
    return _ok("横梁挠度不超过跨度限值（普通 L/200，车棚与跟踪 L/250）", measured)


def post_buckling(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """立柱轴压稳定 N/(φA) 不得大于强度设计值 f，φ 取 0.8。"""
    limit = float(rule.threshold["utilisation_limit"])
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        section = item.post_section
        if section is None:
            continue
        checked += 1
        strength = item.material.strength_mpa
        utilisation = item.post_stress / strength if strength else math.inf
        worst = max(worst, utilisation)
        if utilisation - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "立柱轴压稳定不足",
                    "stress_mpa": round(item.post_stress, 1),
                    "strength_mpa": strength,
                    "axial_kn": round(item.post_axial, 3),
                    "section": section.key,
                    "area_mm2": round(section.area_mm2, 1),
                }
            )
    measured = {"post_items": checked, "max_utilisation": round(worst, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 根立柱轴压稳定不足", measured, {"offenders": offenders})
    return _ok("立柱轴压稳定 N/(φA) 不超过强度设计值", measured)


def galvanizing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """热浸锌层厚度：室外 C3 ≥ 65 μm，C4 沿海 ≥ 85 μm。"""
    table: Mapping[str, float] = rule.threshold
    offenders = []
    worst = None
    for item in _items(ctx):
        if item.material.finish != "hotdip":
            continue
        loads = load_case(ctx.design)
        required = float(table["c4_um"]) if loads.exposure == "C4" else float(table["c3_um"])
        worst = required if worst is None else max(worst, required)
        if item.zinc_um + TOL < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "镀锌层偏薄",
                    "zinc_um": item.zinc_um,
                    "required_um": required,
                    "exposure": loads.exposure,
                }
            )
    measured = {"required_um": worst, "exposure": load_case(ctx.design).exposure}
    if offenders:
        return _bad(f"{len(offenders)} 个单件的镀锌层不足", measured, {"offenders": offenders})
    return _ok("热浸锌层厚度满足室外腐蚀等级要求", measured)


def connector_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """螺栓规格 M10/M12/M16，孔边距 ≥ 1.5d，孔间距 ≥ 3d。"""
    allowed = [float(value) for value in rule.threshold["allowed_bolt_diameters"]]
    edge_factor = float(rule.threshold["edge_factor"])
    pitch_factor = float(rule.threshold["pitch_factor"])
    min_bolts = int(rule.threshold["min_bolts_per_node"])
    offenders = []
    min_edge_ratio = math.inf
    min_pitch_ratio = math.inf
    for item in _items(ctx):
        diameter = item.bolt_diameter
        if not any(abs(diameter - value) <= TOL for value in allowed):
            offenders.append({"item": item.id, "issue": "螺栓规格不在常用范围", "bolt_diameter_mm": diameter, "allowed_mm": allowed})
        connector = item.part("connector")
        if connector is not None and len(connector.holes) < min_bolts:
            offenders.append({"item": item.id, "issue": "每个节点的螺栓数量不足", "holes": len(connector.holes), "required": min_bolts})
        for part in item.plate_parts:
            for hole in part.holes:
                edge = hole_center_margin(hole, part)
                ratio = edge / diameter if diameter else math.inf
                min_edge_ratio = min(min_edge_ratio, ratio)
                if edge + TOL < edge_factor * diameter:
                    offenders.append(
                        {
                            "item": item.id,
                            "part": part.id,
                            "hole": hole.id,
                            "issue": "孔边距不足",
                            "edge_mm": round(edge, 2),
                            "required_mm": round(edge_factor * diameter, 2),
                        }
                    )
            if len(part.holes) >= 2:
                pitch = min_hole_pitch(part)
                ratio = pitch / diameter if diameter else math.inf
                min_pitch_ratio = min(min_pitch_ratio, ratio)
                if pitch + TOL < pitch_factor * diameter:
                    offenders.append(
                        {
                            "item": item.id,
                            "part": part.id,
                            "issue": "孔间距不足",
                            "pitch_mm": round(pitch, 2),
                            "required_mm": round(pitch_factor * diameter, 2),
                        }
                    )
    measured = {
        "min_edge_ratio": round(min_edge_ratio, 3) if min_edge_ratio != math.inf else None,
        "min_pitch_ratio": round(min_pitch_ratio, 3) if min_pitch_ratio != math.inf else None,
        "edge_factor": edge_factor,
        "pitch_factor": pitch_factor,
    }
    if offenders:
        return _bad(f"{len(offenders)} 处连接件孔位或螺栓规格不合格", measured, {"offenders": offenders[:20]})
    return _ok("螺栓规格、孔边距与孔间距满足节点连接要求", measured)


def foundation_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """基础体积按抗倾覆反算，埋深 ≥ 800 mm，混凝土强度不低于 C25。"""
    min_depth = float(rule.threshold["min_depth_mm"])
    offenders = []
    worst_ratio = 0.0
    checked = 0
    for item in _items(ctx):
        foundation = item.foundation
        if foundation is None:
            continue
        checked += 1
        required = item.required_foundation_volume
        ratio = required / foundation.volume_m3 if foundation.volume_m3 else math.inf
        worst_ratio = max(worst_ratio, ratio)
        if foundation.volume_m3 + TOL < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "基础体积不足，抗倾覆不满足",
                    "volume_m3": round(foundation.volume_m3, 4),
                    "required_m3": round(required, 4),
                    "overturning_knm": round(item.overturning_moment, 3),
                }
            )
        if foundation.depth + TOL < min_depth:
            offenders.append(
                {"item": item.id, "issue": "基础埋深不足", "depth_mm": foundation.depth, "required_mm": min_depth}
            )
        if foundation.grade not in CONCRETE_GRADES:
            offenders.append({"item": item.id, "issue": "混凝土强度等级未知", "grade": foundation.grade})
        elif CONCRETE_GRADES.index(foundation.grade) < CONCRETE_GRADES.index("C25"):
            offenders.append({"item": item.id, "issue": "混凝土强度低于 C25", "grade": foundation.grade})
    measured = {"foundation_items": checked, "min_depth_mm": MIN_FOUNDATION_DEPTH_MM, "max_volume_utilisation": round(worst_ratio, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 处基础尺寸不合格", measured, {"offenders": offenders})
    return _ok("基础体积、埋深与混凝土强度满足抗倾覆要求", measured)


def drainage_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """组件排间距按冬至日阴影：间距 ≥ 组件高度 × 1.2。"""
    factor = float(rule.threshold["shadow_factor"])
    offenders = []
    worst = math.inf
    for item in _items(ctx):
        required = item.module_length * factor
        ratio = item.row_spacing / required if required else math.inf
        worst = min(worst, ratio)
        if item.row_spacing + TOL < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "组件排间距不足，冬至日会被前排遮挡",
                    "row_spacing_mm": item.row_spacing,
                    "required_mm": round(required, 1),
                }
            )
    measured = {"min_ratio": round(worst, 3) if worst != math.inf else None, "shadow_factor": factor}
    if offenders:
        return _bad(f"{len(offenders)} 处组件排间距不足", measured, {"offenders": offenders})
    return _ok("组件排间距满足冬至日阴影要求（≥ 组件高 × 1.2）", measured)


def base_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """基础（立柱）间距不得超过 3000 mm。"""
    limit = float(rule.threshold["max_spacing_mm"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        worst = max(worst, item.foundation_spacing)
        if item.foundation_spacing - TOL > limit:
            offenders.append(
                {"item": item.id, "issue": "基础间距过大", "spacing_mm": item.foundation_spacing, "limit_mm": limit}
            )
    measured = {"max_spacing_mm": worst, "limit_mm": limit}
    if offenders:
        return _bad(f"{len(offenders)} 处基础间距超过 {limit:g} mm", measured, {"offenders": offenders})
    return _ok("基础间距不超过 3000 mm", measured)


def steel_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """钢件板厚窗口：Q235/Q355 的钢板与型钢壁厚都在 2.0–8.0 mm。"""
    low = float(rule.threshold["min_mm"])
    high = float(rule.threshold["max_mm"])
    offenders = []
    seen: list[float] = []
    for item in _items(ctx):
        if item.material.kind not in STEEL_KINDS:
            continue
        thickness = item.material.thickness
        seen.append(thickness)
        if thickness + TOL < low or thickness - TOL > high:
            offenders.append(
                {"item": item.id, "issue": "钢板厚度超出窗口", "thickness_mm": thickness, "range_mm": [low, high]}
            )
        for part in item.profile_parts:
            if part.section is None:
                continue
            thickness = section_of(part.section).thickness
            seen.append(thickness)
            if thickness + TOL < low or thickness - TOL > high:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.id,
                        "issue": "型钢壁厚超出窗口",
                        "thickness_mm": thickness,
                        "range_mm": [low, high],
                    }
                )
    measured = {"thicknesses_mm": sorted({round(value, 2) for value in seen}), "range_mm": [low, high]}
    if offenders:
        return _bad(f"{len(offenders)} 处钢件板厚超出 2.0–8.0 mm", measured, {"offenders": offenders})
    return _ok("钢件板厚与型钢壁厚在 2.0–8.0 mm 窗口内", measured)


def aluminum_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """铝件厚度：6063-T5 的板与型材壁厚在 2.0–3.0 mm。"""
    low = float(rule.threshold["min_mm"])
    high = float(rule.threshold["max_mm"])
    kind = str(rule.threshold["kind"])
    offenders = []
    seen: list[float] = []
    for item in _items(ctx):
        if item.material.kind != kind:
            continue
        thickness = item.material.thickness
        seen.append(thickness)
        if thickness + TOL < low or thickness - TOL > high:
            offenders.append(
                {"item": item.id, "issue": "铝板厚度超出窗口", "thickness_mm": thickness, "range_mm": [low, high]}
            )
        for part in item.profile_parts:
            if part.section is None:
                continue
            thickness = section_of(part.section).thickness
            seen.append(thickness)
            if thickness + TOL < low or thickness - TOL > high:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.id,
                        "issue": "铝型材壁厚超出窗口",
                        "thickness_mm": thickness,
                        "range_mm": [low, high],
                    }
                )
    measured = {"thicknesses_mm": sorted({round(value, 2) for value in seen}), "range_mm": [low, high]}
    if offenders:
        return _bad(f"{len(offenders)} 处铝件厚度超出 2.0–3.0 mm", measured, {"offenders": offenders})
    return _ok("铝件板厚与型材壁厚在 2.0–3.0 mm 窗口内", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块钢板件都要放得进 2440×1220 标准板（允许旋转 90°）。"""
    sheet_length = float(rule.threshold["sheet_length_mm"])
    sheet_width = float(rule.threshold["sheet_width_mm"])
    offenders = []
    largest = 0.0
    for item in _items(ctx):
        for part in item.plate_parts:
            fits = (part.length <= sheet_length + TOL and part.width <= sheet_width + TOL) or (
                part.length <= sheet_width + TOL and part.width <= sheet_length + TOL
            )
            largest = max(largest, part.length, part.width)
            if not fits:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.id,
                        "issue": "板件放不进标准板",
                        "size_mm": [part.length, part.width],
                        "sheet_mm": [sheet_length, sheet_width],
                    }
                )
    measured = {"largest_mm": largest, "sheet_mm": [sheet_length, sheet_width]}
    if offenders:
        return _bad(f"{len(offenders)} 块板件放不进 2440×1220 标准板", measured, {"offenders": offenders})
    return _ok("全部钢板件都放得进 2440×1220 标准板（允许旋转）", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


RULE_EVALUATORS = {
    "WIND_LOAD": wind_load,
    "SNOW_LOAD": snow_load,
    "BEAM_STRESS": beam_stress,
    "BEAM_DEFLECTION": beam_deflection,
    "POST_BUCKLING": post_buckling,
    "GALVANIZING": galvanizing,
    "CONNECTOR_SPEC": connector_spec,
    "FOUNDATION_SIZE": foundation_size,
    "DRAINAGE_SPACING": drainage_spacing,
    "BASE_SPACING": base_spacing,
    "STEEL_THICKNESS": steel_thickness,
    "ALUMINUM_THICKNESS": aluminum_thickness,
    "SHEET_FIT": sheet_fit,
    "SHEET_SPACING_RANGE": sheet_spacing,
}
