"""标识/亚克力可加工性规则的评估器。"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import Item

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def item_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """展开尺寸必须放得进板材（允许旋转 90°）。"""
    limit = float(rule.threshold)
    worst = 0.0
    offenders = []
    for item in _items(ctx):
        length, width = item.material.sheet_length, item.material.sheet_width
        fits_a = item.flat_width <= length + limit + TOL and item.flat_height <= width + limit + TOL
        fits_b = item.flat_width <= width + limit + TOL and item.flat_height <= length + limit + TOL
        if fits_a or fits_b:
            continue
        overrun = min(max(item.flat_width - length, item.flat_height - width), max(item.flat_width - width, item.flat_height - length))
        worst = max(worst, overrun)
        offenders.append({"item": item.id, "flat_mm": [round(item.flat_width, 1), round(item.flat_height, 1)], "overrun_mm": round(overrun, 1)})
    measured = {"max_overrun_mm": round(worst, 1)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的展开尺寸超出板材", measured, {"offenders": offenders})
    return _ok("全部展开尺寸放得进对应板材", measured)


def thickness_standard(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """板厚必须是该材料类型的常备规格。"""
    table: Mapping[str, Sequence[float]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        allowed = [float(value) for value in table.get(item.material.kind, [])]
        if not any(abs(item.material.thickness - value) <= TOL for value in allowed):
            offenders.append({"item": item.id, "kind": item.material.kind, "thickness_mm": item.material.thickness, "allowed_mm": allowed})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的板厚不是常备规格", measured, {"offenders": offenders})
    return _ok("板厚均为常备规格", measured)


def text_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """有文字的单件：字高不得小于阈值，否则笔画无法识别。"""
    limit = float(rule.threshold)
    offenders = []
    smallest = None
    for item in _items(ctx):
        if item.text_height <= 0:
            continue
        smallest = item.text_height if smallest is None else min(smallest, item.text_height)
        if item.text_height + TOL < limit:
            offenders.append({"item": item.id, "text_height_mm": item.text_height, "required_mm": limit})
    measured = {"min_text_height_mm": smallest}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的字高小于 {limit:g} mm", measured, {"offenders": offenders})
    return _ok("字高满足最小可读尺寸", measured)


def stroke_width(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """笔画宽度至少为 max(下限, 板厚倍数)，否则切割后易断。"""
    floor = float(rule.threshold.get("min_mm", 2.0))
    factor = float(rule.threshold.get("thickness_factor", 0.4))
    offenders = []
    worst = None
    for item in _items(ctx):
        if item.stroke_width <= 0:
            continue
        required = max(floor, factor * item.material.thickness)
        margin = item.stroke_width - required
        worst = margin if worst is None else min(worst, margin)
        if margin + TOL < 0:
            offenders.append({"item": item.id, "stroke_mm": item.stroke_width, "required_mm": round(required, 2)})
    measured = {"min_margin_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的笔画宽度不足", measured, {"offenders": offenders})
    return _ok("笔画宽度满足切割强度要求", measured)


def hole_edge_distance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """孔边到主面外缘的净距：≥ max(倍板厚, 下限)。"""
    factor = float(rule.threshold.get("thickness_factor", 1.5))
    floor = float(rule.threshold.get("floor_mm", 3.0))
    offenders = []
    worst = None
    for item in _items(ctx):
        x0, y0, x1, y1 = item.main_face
        required = max(factor * item.material.thickness, floor)
        for hole in item.holes:
            distance = min(hole.flat_x - hole.radius - x0, x1 - (hole.flat_x + hole.radius), hole.flat_y - hole.radius - y0, y1 - (hole.flat_y + hole.radius))
            worst = distance if worst is None else min(worst, distance)
            if distance + TOL < required:
                offenders.append({"item": item.id, "hole": hole.id, "distance_mm": round(distance, 2), "required_mm": round(required, 2)})
    measured = {"min_distance_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 个孔离板边过近", measured, {"offenders": offenders})
    return _ok("孔位与板边净距合格", measured)


def hole_diameter(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """挂孔直径下限（悬挂件需要承重）。"""
    limit = float(rule.threshold)
    offenders = []
    smallest = None
    for item in _items(ctx):
        for hole in item.holes:
            smallest = hole.diameter if smallest is None else min(smallest, hole.diameter)
            if hole.diameter + TOL < limit:
                offenders.append({"item": item.id, "hole": hole.id, "diameter_mm": hole.diameter, "required_mm": limit})
    measured = {"min_diameter_mm": smallest}
    if offenders:
        return _bad(f"{len(offenders)} 个孔直径小于 {limit:g} mm", measured, {"offenders": offenders})
    return _ok("挂孔直径合格", measured)


def engrave_depth(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """雕刻深度必须小于板厚并留出余量，不能切穿。"""
    remaining = float(rule.threshold)
    offenders = []
    tightest = None
    for item in _items(ctx):
        if item.engrave_depth <= 0:
            continue
        limit = item.material.thickness - remaining
        margin = limit - item.engrave_depth
        tightest = margin if tightest is None else min(tightest, margin)
        if margin + TOL < 0:
            offenders.append({"item": item.id, "depth_mm": item.engrave_depth, "max_mm": round(limit, 2)})
    measured = {"min_margin_mm": round(tightest, 2) if tightest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的雕刻深度会切穿底材", measured, {"offenders": offenders})
    return _ok("雕刻深度留有余量", measured)


def bend_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """热弯半径不得小于材料允许的最小倍数 × 板厚。"""
    factors: Mapping[str, float] = rule.threshold
    offenders = []
    tightest = None
    for item in _items(ctx):
        factor = float(factors.get(item.material.kind, 1.0))
        required = factor * item.material.thickness
        ratio = item.radius / required if required else 0.0
        tightest = ratio if tightest is None else min(tightest, ratio)
        if item.radius + TOL < required:
            offenders.append({"item": item.id, "kind": item.material.kind, "radius_mm": item.radius, "required_mm": round(required, 2)})
    measured = {"min_ratio": round(tightest, 3) if tightest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的折弯半径过小", measured, {"offenders": offenders})
    return _ok("折弯半径满足材料下限", measured)


def material_process(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """工艺必须与材料兼容：雕刻/UV 不做不锈钢，折弯不做超厚铝塑板等。"""
    allowed: Mapping[str, Sequence[str]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        for process in item.processes():
            kinds = allowed.get(process)
            if kinds is None:
                offenders.append({"item": item.id, "process": process, "issue": "规则未定义该工艺"})
            elif item.material.kind not in kinds:
                offenders.append({"item": item.id, "process": process, "kind": item.material.kind})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处工艺与材料不兼容", measured, {"offenders": offenders})
    return _ok("工艺与材料兼容", measured)


def led_channel(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """LED 槽必须能容纳灯带且不切穿板：宽度、深度下限，深度不超过板厚比例。"""
    min_width = float(rule.threshold.get("min_width_mm", 8.0))
    min_depth = float(rule.threshold.get("min_depth_mm", 5.0))
    max_ratio = float(rule.threshold.get("max_depth_ratio", 0.8))
    offenders = []
    for item in _items(ctx):
        if item.led is None or item.led.count == 0:
            continue
        if item.led.width + TOL < min_width:
            offenders.append({"item": item.id, "issue": "槽宽不足", "width_mm": item.led.width, "required_mm": min_width})
        if item.led.depth + TOL < min_depth:
            offenders.append({"item": item.id, "issue": "槽深不足", "depth_mm": item.led.depth, "required_mm": min_depth})
        if item.led.depth > max_ratio * item.material.thickness + TOL:
            offenders.append(
                {"item": item.id, "issue": "槽深超过板厚比例", "depth_mm": item.led.depth, "max_mm": round(max_ratio * item.material.thickness, 2)}
            )
    measured = {"checked_items": sum(1 for item in _items(ctx) if item.led and item.led.count)}
    if offenders:
        return _bad(f"{len(offenders)} 处 LED 槽尺寸不合格", measured, {"offenders": offenders})
    return _ok("LED 槽尺寸合格", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


def beam_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["beam_kerf_mm"])
    measured = {"beam_kerf_mm": kerf, "range_mm": [low, high]}
    if kerf + TOL < low or kerf - TOL > high:
        return _bad(f"割缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("割缝在设备范围内", measured)


RULE_EVALUATORS = {
    "ITEM_SIZE_WITHIN_SHEET": item_size,
    "THICKNESS_STANDARD": thickness_standard,
    "MIN_TEXT_HEIGHT": text_height,
    "MIN_STROKE_WIDTH": stroke_width,
    "HOLE_EDGE_DISTANCE": hole_edge_distance,
    "HOLE_DIAMETER_MIN": hole_diameter,
    "ENGRAVE_DEPTH_LIMIT": engrave_depth,
    "BEND_RADIUS_MIN": bend_radius,
    "MATERIAL_PROCESS_MATCH": material_process,
    "LED_CHANNEL_SIZE": led_channel,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "BEAM_KERF_RANGE": beam_kerf,
}
