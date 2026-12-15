"""金属吊顶/墙面可加工性规则的评估器。"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import CATEGORY_SPEC, Item

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def thickness_standard(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """板厚必须是该材料类型的常备规格。"""
    table: Mapping[str, Sequence[float]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        allowed = [float(value) for value in table.get(item.material.kind, [])]
        if not any(abs(item.thickness - value) <= TOL for value in allowed):
            offenders.append({"item": item.id, "kind": item.material.kind, "thickness_mm": item.thickness, "allowed_mm": allowed})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的板厚不是常备规格", measured, {"offenders": offenders})
    return _ok("板厚均为常备规格", measured)


def flange_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """折边高度下限与上限：太矮折不出边，太高浪费板面。"""
    min_mm = float(rule.threshold["min_mm"])
    factor = float(rule.threshold["thickness_factor"])
    cap = float(rule.threshold["cap_mm"])
    max_ratio = float(rule.threshold["max_ratio"])
    offenders = []
    tightest = None
    for item in _items(ctx):
        required = max(min_mm, min(factor * item.thickness, cap))
        limit = max_ratio * min(item.width, item.height)
        for bend in item.bends:
            margin = bend.height - required
            tightest = margin if tightest is None else min(tightest, margin)
            if margin + TOL < 0:
                offenders.append({"item": item.id, "bend": bend.id, "issue": "折边过矮", "height_mm": bend.height, "required_mm": round(required, 2)})
            if bend.height > limit + TOL:
                offenders.append({"item": item.id, "bend": bend.id, "issue": "折边过高", "height_mm": bend.height, "max_mm": round(limit, 2)})
    measured = {"min_margin_mm": round(tightest, 2) if tightest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 处折边高度不合格", measured, {"offenders": offenders[:20]})
    return _ok("折边高度满足板厚与板面比例", measured)


def bend_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """折弯半径不得小于材料允许的最小倍数 × 板厚。"""
    factors: Mapping[str, float] = rule.threshold
    offenders = []
    tightest = None
    for item in _items(ctx):
        required = float(factors.get(item.material.kind, 1.0)) * item.thickness
        ratio = item.radius / required if required else 0.0
        tightest = ratio if tightest is None else min(tightest, ratio)
        if item.radius + TOL < required:
            offenders.append({"item": item.id, "kind": item.material.kind, "radius_mm": item.radius, "required_mm": round(required, 2)})
    measured = {"min_ratio": round(tightest, 3) if tightest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的折弯半径过小", measured, {"offenders": offenders})
    return _ok("折弯半径满足材料下限", measured)


def hole_edge_margin(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """孔边到主面外缘的净距。"""
    factor = float(rule.threshold["thickness_factor"])
    floor = float(rule.threshold["floor_mm"])
    offenders = []
    worst = None
    for item in _items(ctx):
        required = max(factor * item.thickness, floor)
        for hole in item.holes:
            distance = min(hole.x - hole.radius, item.width - (hole.x + hole.radius), hole.y - hole.radius, item.height - (hole.y + hole.radius))
            worst = distance if worst is None else min(worst, distance)
            if distance + TOL < required:
                offenders.append({"item": item.id, "hole": hole.id, "distance_mm": round(distance, 2), "required_mm": round(required, 2)})
    measured = {"min_distance_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 个孔离板边过近", measured, {"offenders": offenders[:20]})
    return _ok("孔位与板边净距合格", measured)


def hole_pitch(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """孔与孔之间的净距，避免孔边连通。"""
    clearance = float(rule.threshold["edge_clearance_mm"])
    offenders = []
    worst = None
    for item in _items(ctx):
        for index, first in enumerate(item.holes):
            for second in item.holes[index + 1 :]:
                distance = math.dist((first.x, first.y), (second.x, second.y))
                required = first.radius + second.radius + clearance
                margin = distance - required
                worst = margin if worst is None else min(worst, margin)
                if margin + TOL < 0:
                    offenders.append({"item": item.id, "holes": [first.id, second.id], "distance_mm": round(distance, 2), "required_mm": round(required, 2)})
    measured = {"min_clearance_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 对孔间距不足", measured, {"offenders": offenders[:20]})
    return _ok("孔间距满足最小净距", measured)


def panel_gap(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    gap = float(ctx.design["process"]["panel_gap_mm"])
    measured = {"panel_gap_mm": gap, "range_mm": [low, high]}
    if gap + TOL < low or gap - TOL > high:
        return _bad(f"板缝 {gap:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("板缝在安装允许范围内", measured)


def keel_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    table: Mapping[str, float] = rule.threshold
    offenders = []
    worst = None
    for item in _items(ctx):
        application = str(CATEGORY_SPEC[item.category]["application"])
        limit = float(table.get(application, max(table.values())))
        ratio = item.keel_spacing / limit
        worst = ratio if worst is None else max(worst, ratio)
        if item.keel_spacing > limit + TOL:
            offenders.append({"item": item.id, "application": application, "keel_spacing_mm": item.keel_spacing, "max_mm": limit})
    measured = {"max_ratio": round(worst, 3) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的龙骨间距过大", measured, {"offenders": offenders})
    return _ok("龙骨间距满足吊顶/墙面要求", measured)


def coating_match(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    allowed: Mapping[str, Sequence[str]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        kinds = allowed.get(item.coating)
        if kinds is None:
            offenders.append({"item": item.id, "coating": item.coating, "issue": "规则未定义该涂层"})
        elif item.material.kind not in kinds:
            offenders.append({"item": item.id, "coating": item.coating, "kind": item.material.kind})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处涂层与材料不兼容", measured, {"offenders": offenders})
    return _ok("涂层与材料兼容", measured)


def access_panel_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    offenders = []
    for item in _items(ctx):
        if item.category != "access_panel":
            continue
        if min(item.width, item.height) + TOL < low or max(item.width, item.height) - TOL > high:
            offenders.append({"item": item.id, "size_mm": [item.width, item.height], "range_mm": [low, high]})
    if offenders:
        return _bad(f"{len(offenders)} 个检修口尺寸超出标准", {"checked": len(_items(ctx))}, {"offenders": offenders})
    return _ok("检修口尺寸在标准范围内", {"checked": len(_items(ctx))})


def panel_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    limit = float(rule.threshold)
    offenders = []
    for item in _items(ctx):
        fits_a = item.flat_width <= item.material.sheet_length + limit + TOL and item.flat_height <= item.material.sheet_width + limit + TOL
        fits_b = item.flat_width <= item.material.sheet_width + limit + TOL and item.flat_height <= item.material.sheet_length + limit + TOL
        if not (fits_a or fits_b):
            offenders.append({"item": item.id, "flat_mm": [round(item.flat_width, 1), round(item.flat_height, 1)]})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的展开尺寸放不进板材", measured, {"offenders": offenders})
    return _ok("展开尺寸放得进对应板材", measured)


def perforation_ratio(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    limit = float(rule.threshold["max_ratio"])
    offenders = []
    worst = None
    for item in _items(ctx):
        hole_area = sum(math.pi * hole.radius**2 for hole in item.holes)
        face = item.width * item.height
        ratio = hole_area / face if face else 0.0
        worst = ratio if worst is None else max(worst, ratio)
        if ratio > limit + TOL:
            offenders.append({"item": item.id, "ratio": round(ratio, 4), "limit": limit})
    measured = {"max_ratio": round(worst, 4) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的开孔率超过 {limit:.0%}", measured, {"offenders": offenders})
    return _ok("开孔率在允许范围内", measured)


def flange_count(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    minimum = int(rule.threshold)
    offenders = []
    for item in _items(ctx):
        if len(item.bends) < minimum:
            offenders.append({"item": item.id, "bends": len(item.bends), "required": minimum})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的折边数量不足", measured, {"offenders": offenders})
    return _ok("折边数量满足安装要求", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


def laser_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["laser_kerf_mm"])
    measured = {"laser_kerf_mm": kerf, "range_mm": [low, high]}
    if kerf + TOL < low or kerf - TOL > high:
        return _bad(f"激光割缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("激光割缝在设备范围内", measured)


RULE_EVALUATORS = {
    "THICKNESS_STANDARD": thickness_standard,
    "FLANGE_HEIGHT": flange_height,
    "BEND_RADIUS_MIN": bend_radius,
    "HOLE_EDGE_MARGIN": hole_edge_margin,
    "HOLE_PITCH": hole_pitch,
    "PANEL_GAP_RANGE": panel_gap,
    "KEEL_SPACING_MAX": keel_spacing,
    "COATING_MATCH": coating_match,
    "ACCESS_PANEL_SIZE": access_panel_size,
    "PANEL_SIZE_WITHIN_SHEET": panel_size,
    "PERFORATION_RATIO": perforation_ratio,
    "FLANGE_COUNT_MIN": flange_count,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "LASER_KERF_RANGE": laser_kerf,
}
