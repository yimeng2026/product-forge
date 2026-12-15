"""钣金可制造性规则的评估器。

规则包决定阈值与严重度，这里给出计算方式。所有判据都基于展开图上的真实坐标：
孔到折弯线的净距、孔到主面边缘的净距、翻边高度、板厚与牌号的匹配等。
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import FINISHES, Part

TOL = 1e-6


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _parts(ctx: RuleContext) -> Sequence[Part]:
    (parts,) = ctx.require("parts")
    return parts


def flat_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """展开尺寸必须放得进所选材料的板材（允许旋转 90°）。"""
    limit = float(rule.threshold)
    worst = 0.0
    offenders = []
    for part in _parts(ctx):
        length, width = part.material.sheet_length, part.material.sheet_width
        fits_a = part.flat_width <= length + limit + TOL and part.flat_height <= width + limit + TOL
        fits_b = part.flat_width <= width + limit + TOL and part.flat_height <= length + limit + TOL
        if fits_a or fits_b:
            continue
        overrun = min(
            max(part.flat_width - length, part.flat_height - width),
            max(part.flat_width - width, part.flat_height - length),
        )
        worst = max(worst, overrun)
        offenders.append(
            {"part": part.id, "flat_mm": [round(part.flat_width, 1), round(part.flat_height, 1)], "overrun_mm": round(overrun, 2)}
        )
    measured = {"max_overrun_mm": round(worst, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 种零件的展开尺寸超出板材", measured, {"offenders": offenders})
    return _ok("全部展开尺寸放得进对应板材", measured)


def bend_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """折弯内半径不得小于材料牌号允许的最小倍数 × 板厚。"""
    factors: Mapping[str, float] = rule.threshold
    offenders = []
    tightest = None
    for part in _parts(ctx):
        factor = float(factors.get(part.material.grade, 1.0))
        required = factor * part.thickness
        ratio = part.radius / required if required else 0.0
        tightest = ratio if tightest is None else min(tightest, ratio)
        if part.radius + TOL < required:
            offenders.append(
                {"part": part.id, "grade": part.material.grade, "radius_mm": round(part.radius, 3), "required_mm": round(required, 3)}
            )
    measured = {"min_ratio": round(tightest, 3) if tightest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种零件的折弯半径小于牌号下限", measured, {"offenders": offenders})
    return _ok("折弯半径满足牌号最小倍数要求", measured)


def bend_to_hole(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """孔边到折弯线的净距不得小于阈值，避免折弯时孔被拉变形。"""
    limit = float(rule.threshold)
    offenders = []
    worst = None
    for part in _parts(ctx):
        vertical_lines = [bend.line_offset for bend in part.bends if bend.axis == "x"]
        horizontal_lines = [bend.line_offset for bend in part.bends if bend.axis == "y"]
        for hole in part.holes:
            distances = [abs(hole.flat_x - line) for line in vertical_lines]
            distances += [abs(hole.flat_y - line) for line in horizontal_lines]
            if not distances:
                continue
            clearance = min(distances) - hole.radius
            worst = clearance if worst is None else min(worst, clearance)
            if clearance + TOL < limit:
                offenders.append({"part": part.id, "hole": hole.id, "clearance_mm": round(clearance, 2)})
    measured = {"min_clearance_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 个孔离折弯线过近", measured, {"offenders": offenders[:20]})
    return _ok("所有孔与折弯线保持安全净距", measured)


def flange_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """翻边高度必须覆盖折弯圆弧与夹持量：h ≥ R + 2T（倍数可配）。"""
    factor = float(rule.threshold.get("thickness_factor", 2.0))
    offenders = []
    worst = None
    for part in _parts(ctx):
        required = part.radius + factor * part.thickness
        for bend in part.bends:
            margin = bend.height - required
            worst = margin if worst is None else min(worst, margin)
            if margin + TOL < 0:
                offenders.append(
                    {"part": part.id, "bend": bend.id, "height_mm": round(bend.height, 2), "required_mm": round(required, 2)}
                )
    measured = {"min_margin_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 条翻边高度不足", measured, {"offenders": offenders})
    return _ok("翻边高度满足夹持要求", measured)


def hole_edge_distance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """孔边到主面外缘的净距：≥ max(倍板厚, 下限)。"""
    factor = float(rule.threshold.get("thickness_factor", 1.5))
    floor = float(rule.threshold.get("floor_mm", 1.0))
    offenders = []
    worst = None
    for part in _parts(ctx):
        x0, y0, x1, y1 = part.main_face
        required = max(factor * part.thickness, floor)
        for hole in part.holes:
            radius = hole.radius
            distance = min(hole.flat_x - radius - x0, x1 - (hole.flat_x + radius), hole.flat_y - radius - y0, y1 - (hole.flat_y + radius))
            worst = distance if worst is None else min(worst, distance)
            if distance + TOL < required:
                offenders.append({"part": part.id, "hole": hole.id, "distance_mm": round(distance, 2), "required_mm": round(required, 2)})
    measured = {"min_distance_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 个孔离板边过近", measured, {"offenders": offenders[:20]})
    return _ok("孔位与板边净距合格", measured)


def hole_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """圆孔直径、腰形孔宽度不得小于板厚（激光/冲孔都能做的最小特征）。"""
    factor = float(rule.threshold.get("thickness_factor", 1.0))
    floor = float(rule.threshold.get("floor_mm", 1.0))
    offenders = []
    smallest = None
    for part in _parts(ctx):
        required = max(factor * part.thickness, floor)
        for hole in part.holes:
            size = float(hole.diameter or hole.width or 0.0)
            smallest = size if smallest is None else min(smallest, size)
            if size + TOL < required:
                offenders.append({"part": part.id, "hole": hole.id, "size_mm": round(size, 2), "required_mm": round(required, 2)})
    measured = {"min_size_mm": round(smallest, 2) if smallest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 个孔小于最小可加工尺寸", measured, {"offenders": offenders[:20]})
    return _ok("孔的尺寸满足最下板厚要求", measured)


def hole_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """相邻孔之间的净距：≥ max(倍板厚, 下限)。"""
    factor = float(rule.threshold.get("thickness_factor", 0.5))
    floor = float(rule.threshold.get("floor_mm", 2.0))
    offenders = []
    worst = None
    for part in _parts(ctx):
        required = max(factor * part.thickness, floor)
        holes = part.holes
        for i in range(len(holes)):
            for j in range(i + 1, len(holes)):
                a, b = holes[i], holes[j]
                gap = math.hypot(a.flat_x - b.flat_x, a.flat_y - b.flat_y) - a.radius - b.radius
                worst = gap if worst is None else min(worst, gap)
                if gap + TOL < required:
                    offenders.append({"part": part.id, "holes": [a.id, b.id], "gap_mm": round(gap, 2), "required_mm": round(required, 2)})
    measured = {"min_gap_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 对孔间距过小", measured, {"offenders": offenders[:20]})
    return _ok("孔间距合格", measured)


def grade_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """牌号与板厚必须匹配：每种牌号有自己的可加工板厚区间。"""
    ranges: Mapping[str, Sequence[float]] = rule.threshold
    offenders = []
    checked = 0
    for part in _parts(ctx):
        if part.material.grade not in ranges:
            offenders.append({"part": part.id, "issue": f"未登记的牌号 {part.material.grade}"})
            continue
        low, high = ranges[part.material.grade]
        checked += 1
        thickness = part.thickness
        if thickness + TOL < float(low) or thickness - TOL > float(high):
            offenders.append(
                {"part": part.id, "grade": part.material.grade, "thickness_mm": thickness, "range_mm": [float(low), float(high)]}
            )
    measured = {"checked_parts": checked}
    if offenders:
        return _bad(f"{len(offenders)} 种零件的牌号与板厚不匹配", measured, {"offenders": offenders})
    return _ok("牌号与板厚匹配", measured)


def finish_match(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """表面处理必须与牌号兼容（例如阳极氧化只做铝件）。"""
    allowed: Mapping[str, Sequence[str]] = rule.threshold
    offenders = []
    for part in _parts(ctx):
        if part.finish not in FINISHES:
            offenders.append({"part": part.id, "issue": f"未知表面处理 {part.finish}"})
            continue
        grades = allowed.get(part.finish)
        if grades is None:
            offenders.append({"part": part.id, "issue": f"规则未定义表面处理 {part.finish}"})
        elif part.material.grade not in grades:
            offenders.append({"part": part.id, "finish": part.finish, "grade": part.material.grade})
    measured = {"parts": len(_parts(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种零件的表面处理与材料不兼容", measured, {"offenders": offenders})
    return _ok("表面处理与材料兼容", measured)


def laser_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """激光割缝必须在设备可调范围内。"""
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["beam_kerf_mm"])
    measured = {"beam_kerf_mm": kerf, "range_mm": [low, high]}
    if kerf + TOL < low or kerf - TOL > high:
        return _bad(f"割缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("割缝在设备范围内", measured)


def weld_ratio(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """焊缝长度占比过大时提示变形风险（默认 warning，不阻断交付）。"""
    limit = float(rule.threshold)
    offenders = []
    worst = 0.0
    for part in _parts(ctx):
        perimeter = 2 * (part.width + part.height)
        ratio = part.weld_length_mm / perimeter if perimeter else 0.0
        worst = max(worst, ratio)
        if ratio > limit + TOL:
            offenders.append({"part": part.id, "ratio": round(ratio, 3), "limit": limit})
    measured = {"max_ratio": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 种零件的焊缝占比超过 {limit:.0%}", measured, {"offenders": offenders})
    return _ok("焊缝长度占比在合理范围", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """排版割缝间距必须在工艺窗口内。"""
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"割缝间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版割缝间距在工艺窗口内", measured)


RULE_EVALUATORS = {
    "FLAT_SIZE_WITHIN_SHEET": flat_size,
    "BEND_RADIUS_MIN": bend_radius,
    "BEND_TO_HOLE_MIN": bend_to_hole,
    "FLANGE_HEIGHT_MIN": flange_height,
    "HOLE_EDGE_DISTANCE": hole_edge_distance,
    "HOLE_DIAMETER_MIN": hole_size,
    "HOLE_SPACING_MIN": hole_spacing,
    "GRADE_THICKNESS_RANGE": grade_thickness,
    "FINISH_MATCH": finish_match,
    "LASER_KERF_RANGE": laser_kerf,
    "WELD_RATIO_MAX": weld_ratio,
    "SHEET_SPACING_RANGE": sheet_spacing,
}
