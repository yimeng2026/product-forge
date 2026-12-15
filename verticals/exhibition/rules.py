"""展陈/展台可加工性与搭建安全规则的评估器。

规则包决定阈值，评估器只读 ``rule.threshold``，不写死任何数值；每条规则对不适用的
单件返回 PASS，这样展柜、灯箱、地台共用一套规则包也不会互相干扰。
"""

from __future__ import annotations

from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import CATEGORY_SPEC, RATING_RANK, Item

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def booth_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """展位与外形的尺寸窗口：品类外形限值、标准展位不超柱网、总高不超场馆净高。"""
    table: Mapping[str, Mapping[str, float]] = rule.threshold["categories"]
    venue = ctx.design["venue"]
    grid = float(venue["booth_grid_mm"])
    ceiling = float(venue["ceiling_height_mm"])
    offenders = []
    worst_height = 0.0
    for item in _items(ctx):
        limits = table.get(item.category, {})
        for dimension, value in (("width", item.width), ("height", item.height), ("depth", item.depth)):
            limit = float(limits.get(f"max_{dimension}_mm", 0.0))
            if limit and value > limit + TOL:
                offenders.append(
                    {"item": item.id, "dimension": dimension, "value_mm": value, "limit_mm": limit}
                )
        if item.structure == "booth":
            if CATEGORY_SPEC[item.category]["standard"] and (item.width > grid + TOL or item.depth > grid + TOL):
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "展位超出场地柱网",
                        "size_mm": [item.width, item.depth],
                        "grid_mm": grid,
                    }
                )
            if item.height > ceiling + TOL:
                offenders.append(
                    {"item": item.id, "issue": "展位高过场馆净高", "height_mm": item.height, "ceiling_mm": ceiling}
                )
        worst_height = max(worst_height, item.height)
    measured = {"checked": len(_items(ctx)), "max_height_mm": round(worst_height, 1), "grid_mm": grid}
    if offenders:
        return _bad(f"{len(offenders)} 处展位或单件尺寸超限", measured, {"offenders": offenders})
    return _ok("展位与单件尺寸落在场地窗口内", measured)


def aisle_clearance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """外挑件不得侵占通道：外挑之后剩余净宽必须不小于下限。"""
    min_clearance = float(rule.threshold["min_clearance_mm"])
    aisle = float(ctx.design["venue"]["aisle_width_mm"])
    offenders = []
    worst = None
    for item in _items(ctx):
        remaining = aisle - item.overhang_mm
        worst = remaining if worst is None else min(worst, remaining)
        if remaining + TOL < min_clearance:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "外挑侵占通道",
                    "overhang_mm": item.overhang_mm,
                    "remaining_mm": round(remaining, 1),
                    "required_mm": min_clearance,
                }
            )
    measured = {"aisle_width_mm": aisle, "min_remaining_mm": round(worst, 1) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 处外挑侵占通道", measured, {"offenders": offenders})
    return _ok("外挑之后通道净宽满足要求", measured)


def structure_stability(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """高宽比与抗倾覆配重：细高展具必须压足配重。"""
    aspect_table: Mapping[str, float] = rule.threshold["max_aspect"]
    ballast_structures = {str(value) for value in rule.threshold["ballast_structures"]}
    ratio = float(rule.threshold["min_ballast_ratio"])
    offenders = []
    worst_aspect = 0.0
    worst_ballast = 0.0
    for item in _items(ctx):
        limit = float(aspect_table.get(item.structure, aspect_table.get("default", 3.0)))
        worst_aspect = max(worst_aspect, item.aspect_ratio)
        if item.aspect_ratio - TOL > limit:
            offenders.append(
                {"item": item.id, "issue": "高宽比过大", "aspect": round(item.aspect_ratio, 3), "limit": limit}
            )
        if item.structure in ballast_structures:
            required = item.self_weight_kg * ratio
            worst_ballast = max(worst_ballast, required)
            if item.ballast_kg + TOL < required:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "配重不足，存在倾覆风险",
                        "ballast_kg": round(item.ballast_kg, 2),
                        "required_kg": round(required, 2),
                    }
                )
    measured = {"max_aspect": round(worst_aspect, 3), "max_required_ballast_kg": round(worst_ballast, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 处结构稳定性不合格", measured, {"offenders": offenders})
    return _ok("高宽比与配重满足抗倾覆要求", measured)


def connector_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每个连接件承担的重量不得超过许用值。"""
    limit = float(rule.threshold["max_kg_per_connector"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        load = item.connector_load_kg
        worst = max(worst, load)
        if load - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "连接件超载",
                    "load_kg": round(load, 2),
                    "connectors": item.connector_count,
                    "limit_kg": limit,
                }
            )
    measured = {"max_connector_load_kg": round(worst, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 处连接件超载", measured, {"offenders": offenders})
    return _ok("每个连接件承担的重量在许用范围内", measured)


def fire_rating(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """材料防火等级必须达到大型室内展馆的下限。"""
    required_table: Mapping[str, str] = rule.threshold["required"]
    offenders = []
    seen: dict[str, str] = {}
    for item in _items(ctx):
        for material in item.materials.values():
            required = required_table.get(material.kind)
            if required is None:
                continue
            seen[material.kind] = material.fire_rating
            if RATING_RANK[material.fire_rating] < RATING_RANK[str(required)]:
                offenders.append(
                    {
                        "item": item.id,
                        "material": material.id,
                        "kind": material.kind,
                        "fire_rating": material.fire_rating,
                        "required": required,
                    }
                )
    measured = dict(sorted(seen.items()))
    if offenders:
        return _bad(f"{len(offenders)} 处材料防火等级不足", measured, {"offenders": offenders})
    return _ok("材料防火等级满足展馆要求", measured)


def lightbox_power(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """灯箱功率密度不得超过上限，否则亮度刺眼且供电回路吃紧。"""
    limit = float(rule.threshold["max_w_per_m2"])
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        if item.structure != "lightbox":
            continue
        checked += 1
        density = item.power_density_w_m2
        worst = max(worst, density)
        if density - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "灯箱功率密度过大",
                    "power_w": round(item.power_w, 2),
                    "density_w_m2": round(density, 2),
                    "limit_w_m2": limit,
                }
            )
    measured = {"checked": checked, "max_power_density_w_m2": round(worst, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 个灯箱功率密度超限", measured, {"offenders": offenders})
    return _ok("灯箱功率密度在允许范围内", measured)


def lightbox_heat(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """灯箱温升与散热孔面积：温升超限会烤黄亚克力，通风不足会加速光衰。"""
    max_rise = float(rule.threshold["max_temp_rise_k"])
    vent_watts = float(rule.threshold["vent_w_per_cm2"])
    offenders = []
    worst_rise = 0.0
    worst_margin = None
    checked = 0
    for item in _items(ctx):
        if item.structure != "lightbox":
            continue
        checked += 1
        worst_rise = max(worst_rise, item.temp_rise_k)
        required_vent = item.power_w / vent_watts
        margin = item.vent_area_cm2 - required_vent
        worst_margin = margin if worst_margin is None else min(worst_margin, margin)
        if item.temp_rise_k - TOL > max_rise:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "灯箱温升超限",
                    "temp_rise_k": round(item.temp_rise_k, 2),
                    "limit_k": max_rise,
                }
            )
        if margin < -TOL:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "散热孔面积不足",
                    "vent_cm2": round(item.vent_area_cm2, 2),
                    "required_cm2": round(required_vent, 2),
                }
            )
    measured = {
        "checked": checked,
        "max_temp_rise_k": round(worst_rise, 2),
        "min_vent_margin_cm2": round(worst_margin, 3) if worst_margin is not None else None,
    }
    if offenders:
        return _bad(f"{len(offenders)} 个灯箱温升或散热不合格", measured, {"offenders": offenders})
    return _ok("灯箱温升与散热面积合格", measured)


def platform_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """地台面载荷（活载 + 面板自重）不得超过许用值。"""
    limit = float(rule.threshold["max_kg_m2"])
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        if item.structure != "platform":
            continue
        checked += 1
        areal = item.load_kg_m2 + item.panel_areal_kg_m2
        worst = max(worst, areal)
        if areal - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "地台面载荷超限",
                    "areal_kg_m2": round(areal, 2),
                    "limit_kg_m2": limit,
                }
            )
    measured = {"checked": checked, "max_areal_kg_m2": round(worst, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 个地台面载荷超限", measured, {"offenders": offenders})
    return _ok("地台面载荷在许用范围内", measured)


def platform_deflection(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """地台横梁按简支梁算挠度，跨度的 1/N 是硬上限。"""
    divisor = float(rule.threshold["limit_divisor"])
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        if item.structure != "platform":
            continue
        checked += 1
        limit = item.beam_span_mm / divisor
        ratio = item.deflection_mm / limit if limit > 0 else 0.0
        worst = max(worst, ratio)
        if item.deflection_mm - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "地台横梁挠度超限",
                    "deflection_mm": round(item.deflection_mm, 3),
                    "limit_mm": round(limit, 3),
                    "span_mm": item.beam_span_mm,
                    "series": item.frame_series,
                }
            )
    measured = {"checked": checked, "max_deflection_ratio": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 个地台挠度超限", measured, {"offenders": offenders})
    return _ok("地台横梁挠度在跨度允许值内", measured)


def reuse_module(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """拆装复用：连接方式的复用次数下限，以及模块不得超过运输尺寸上限。"""
    table: Mapping[str, int] = rule.threshold["min_cycles"]
    max_module = float(rule.threshold["max_module_mm"])
    offenders = []
    largest = 0.0
    for item in _items(ctx):
        required = int(table.get(item.connection, 1))
        largest = max(largest, item.module_max_used_mm)
        if item.reuse_cycles < required:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "复用次数低于连接方式下限",
                    "connection": item.connection,
                    "reuse_cycles": item.reuse_cycles,
                    "required": required,
                }
            )
        if item.module_max_used_mm - TOL > max_module:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "模块尺寸超过运输上限",
                    "module_max_used_mm": round(item.module_max_used_mm, 1),
                    "limit_mm": max_module,
                }
            )
        if item.module_max_mm - TOL > max_module:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "模块上限设置超过运输上限",
                    "module_max_mm": round(item.module_max_mm, 1),
                    "limit_mm": max_module,
                }
            )
    measured = {"max_module_used_mm": round(largest, 1), "limit_mm": max_module}
    if offenders:
        return _bad(f"{len(offenders)} 处拆装复用不合格", measured, {"offenders": offenders})
    return _ok("连接件复用次数与模块尺寸满足拆装运输要求", measured)


def acrylic_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """亚克力板厚：整板面积越大越要加厚，否则中部会鼓、灯箱会发黄。"""
    min_thickness = float(rule.threshold["min_thickness_mm"])
    large_area = float(rule.threshold["large_area_m2"])
    large_min = float(rule.threshold["large_min_thickness_mm"])
    offenders = []
    thinnest = None
    checked = 0
    for item in _items(ctx):
        materials = {material.id: material for material in item.materials.values()}
        for part in item.parts:
            material = materials.get(part.material_id)
            if material is None or material.kind != "acrylic":
                continue
            checked += 1
            thinnest = material.thickness if thinnest is None else min(thinnest, material.thickness)
            parent_area = part.parent_length * part.parent_width / 1_000_000.0
            if material.thickness + TOL < min_thickness:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.id,
                        "issue": "亚克力板厚低于下限",
                        "thickness_mm": material.thickness,
                        "required_mm": min_thickness,
                    }
                )
            elif parent_area + TOL >= large_area and material.thickness + TOL < large_min:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.id,
                        "issue": "大面积亚克力板厚不足",
                        "parent_area_m2": round(parent_area, 3),
                        "thickness_mm": material.thickness,
                        "required_mm": large_min,
                    }
                )
    measured = {"checked": checked, "min_thickness_mm": thinnest}
    if offenders:
        return _bad(f"{len(offenders)} 处亚克力板厚不合格", measured, {"offenders": offenders})
    return _ok("亚克力板厚与整板面积匹配", measured)


def print_area(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """喷绘画面占面材总面积的比例不得过高，否则展具本体被画面挤掉。"""
    limit = float(rule.threshold["max_ratio"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        ratio = item.print_ratio
        worst = max(worst, ratio)
        if ratio - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "喷绘面积占比过大",
                    "print_ratio": round(ratio, 3),
                    "print_area_m2": round(item.print_area_m2, 3),
                    "limit": limit,
                }
            )
    measured = {"max_print_ratio": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 处喷绘面积占比超限", measured, {"offenders": offenders})
    return _ok("喷绘面积占比在允许范围内", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块面材模块都必须放得进材料整板（允许旋转 90°）。"""
    allow_rotation = bool(rule.threshold["allow_rotation"])
    offenders = []
    largest = 0.0
    for item in _items(ctx):
        materials = {material.id: material for material in item.materials.values()}
        for part in item.parts:
            material = materials.get(part.material_id)
            if material is None:
                continue
            largest = max(largest, part.max_side_mm)
            fits = part.length <= material.sheet_length + TOL and part.width <= material.sheet_width + TOL
            if allow_rotation:
                fits = fits or (
                    part.length <= material.sheet_width + TOL and part.width <= material.sheet_length + TOL
                )
            if not fits:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.id,
                        "issue": "模块放不进整板",
                        "size_mm": [round(part.length, 1), round(part.width, 1)],
                        "sheet_mm": [material.sheet_length, material.sheet_width],
                    }
                )
    measured = {"max_part_side_mm": round(largest, 1), "allow_rotation": allow_rotation}
    if offenders:
        return _bad(f"{len(offenders)} 块模块放不进整板", measured, {"offenders": offenders})
    return _ok("全部面材模块都能排进标准整板", measured)


def sheet_spacing_range(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


RULE_EVALUATORS = {
    "BOOTH_SIZE": booth_size,
    "AISLE_CLEARANCE": aisle_clearance,
    "STRUCTURE_STABILITY": structure_stability,
    "CONNECTOR_LOAD": connector_load,
    "FIRE_RATING": fire_rating,
    "LIGHTBOX_POWER": lightbox_power,
    "LIGHTBOX_HEAT": lightbox_heat,
    "PLATFORM_LOAD": platform_load,
    "PLATFORM_DEFLECTION": platform_deflection,
    "REUSE_MODULE": reuse_module,
    "ACRYLIC_THICKNESS": acrylic_thickness,
    "PRINT_AREA": print_area,
    "SHEET_FIT": sheet_fit,
    "SHEET_SPACING_RANGE": sheet_spacing_range,
}
