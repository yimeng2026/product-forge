"""石材/玻璃可加工性规则的评估器。

判据都作用在单件平面图上：开孔到板边的净距、开孔之间的净距、边缘造型与厚度/材质的匹配、
倒角尺寸、切割刀缝等。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import Piece, rect_gap

TOL = 1e-6


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _pieces(ctx: RuleContext) -> Sequence[Piece]:
    (pieces,) = ctx.require("pieces")
    return pieces


def _limit(rule: Rule, piece: Piece) -> float:
    table = rule.threshold
    key = "glass_mm" if piece.material.is_glass else "stone_mm"
    return float(table[key])


def piece_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """单件尺寸必须放得进所选板材（允许旋转 90°）。"""
    limit = float(rule.threshold)
    worst = 0.0
    offenders = []
    for piece in _pieces(ctx):
        length, width = piece.material.sheet_length, piece.material.sheet_width
        fits_a = piece.width <= length + limit + TOL and piece.height <= width + limit + TOL
        fits_b = piece.width <= width + limit + TOL and piece.height <= length + limit + TOL
        if fits_a or fits_b:
            continue
        overrun = min(
            max(piece.width - length, piece.height - width),
            max(piece.width - width, piece.height - length),
        )
        worst = max(worst, overrun)
        offenders.append({"piece": piece.id, "size_mm": [round(piece.width, 1), round(piece.height, 1)], "overrun_mm": round(overrun, 2)})
    measured = {"max_overrun_mm": round(worst, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件超出板材尺寸", measured, {"offenders": offenders})
    return _ok("全部单件放得进对应板材", measured)


def thickness_allowed(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """板厚必须在常备规格内（15/20/30 mm）。"""
    allowed = [float(value) for value in rule.threshold]
    offenders = []
    for piece in _pieces(ctx):
        thickness = piece.material.thickness
        if not any(abs(thickness - value) <= TOL for value in allowed):
            offenders.append({"piece": piece.id, "thickness_mm": thickness, "allowed_mm": allowed})
    measured = {"checked": len(_pieces(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的板厚不是常备规格", measured, {"offenders": offenders})
    return _ok("板厚均为常备规格", measured)


def opening_edge_distance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """开孔（含圆孔）到单件外缘的净距：石材 ≥ 60 mm，玻璃 ≥ 40 mm。"""
    offenders = []
    worst = None
    for piece in _pieces(ctx):
        limit = _limit(rule, piece)
        for label, bounds in piece.opening_rects:
            distance = min(bounds[0], bounds[1], piece.width - bounds[2], piece.height - bounds[3])
            worst = distance if worst is None else min(worst, distance)
            if distance + TOL < limit:
                offenders.append({"piece": piece.id, "opening": label, "distance_mm": round(distance, 1), "required_mm": limit})
    measured = {"min_distance_mm": round(worst, 1) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 个开孔离板边过近", measured, {"offenders": offenders[:20]})
    return _ok("开孔与板边净距合格", measured)


def opening_gap(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """开孔之间的净距：大孔（水槽/灶孔）之间要求更宽，小圆孔可以贴近大孔。"""
    table = rule.threshold
    offenders = []
    worst = None
    for piece in _pieces(ctx):
        if piece.material.is_glass:
            cutout_gap, hole_gap = float(table["glass_cutout_mm"]), float(table["glass_hole_mm"])
        else:
            cutout_gap, hole_gap = float(table["stone_cutout_mm"]), float(table["stone_hole_mm"])
        rects = piece.opening_rects
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                both_cutouts = rects[i][0] == "cutout" and rects[j][0] == "cutout"
                limit = cutout_gap if both_cutouts else hole_gap
                gap = rect_gap(rects[i][1], rects[j][1])
                worst = gap if worst is None else min(worst, gap)
                if gap + TOL < limit:
                    offenders.append(
                        {
                            "piece": piece.id,
                            "openings": [rects[i][0], rects[j][0]],
                            "gap_mm": round(gap, 1),
                            "required_mm": limit,
                        }
                    )
    measured = {"min_gap_mm": round(worst, 1) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 处开孔间距不足", measured, {"offenders": offenders[:20]})
    return _ok("开孔间距合格", measured)


def hole_diameter(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """圆孔直径下限：石材 ≥ 30 mm，玻璃 ≥ 20 mm。"""
    offenders = []
    smallest = None
    for piece in _pieces(ctx):
        limit = _limit(rule, piece)
        for hole in piece.holes:
            smallest = hole.diameter if smallest is None else min(smallest, hole.diameter)
            if hole.diameter + TOL < limit:
                offenders.append({"piece": piece.id, "hole": hole.id, "diameter_mm": hole.diameter, "required_mm": limit})
    measured = {"min_diameter_mm": smallest}
    if offenders:
        return _bad(f"{len(offenders)} 个圆孔直径小于下限", measured, {"offenders": offenders})
    return _ok("圆孔直径合格", measured)


def edge_profile_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """边缘造型与板厚、材质必须匹配（例如玻璃不做 ogee，bullnose 需 ≥ 20 mm）。"""
    min_thickness: Mapping[str, float] = rule.threshold.get("min_thickness", {})
    allowed_kind: Mapping[str, Sequence[str]] = rule.threshold.get("allowed_kind", {})
    offenders = []
    for piece in _pieces(ctx):
        if piece.material.is_glass:
            allowed = allowed_kind.get("glass")
            if allowed is not None and piece.edge_profile not in allowed:
                offenders.append({"piece": piece.id, "profile": piece.edge_profile, "kind": "glass", "issue": "玻璃不支持该造型"})
                continue
        required = float(min_thickness.get(piece.edge_profile, 0.0))
        if piece.material.thickness + TOL < required:
            offenders.append(
                {"piece": piece.id, "profile": piece.edge_profile, "thickness_mm": piece.material.thickness, "required_mm": required}
            )
        if piece.profiled_edges and piece.edge_profile == "flat":
            offenders.append({"piece": piece.id, "profile": "flat", "issue": "flat 边不需要磨边，请从 profiled_edges 去掉"})
    measured = {"checked": len(_pieces(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处边缘造型与厚度/材质不匹配", measured, {"offenders": offenders})
    return _ok("边缘造型与厚度、材质匹配", measured)


def chamfer_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """倒角尺寸必须在 [下限, 板厚 × 比例] 之间。"""
    floor = float(rule.threshold.get("min_mm", 2.0))
    ratio = float(rule.threshold.get("max_ratio", 0.25))
    offenders = []
    for piece in _pieces(ctx):
        ceiling = piece.material.thickness * ratio
        for chamfer in piece.chamfers:
            if chamfer.size + TOL < floor or chamfer.size - TOL > ceiling:
                offenders.append(
                    {"piece": piece.id, "chamfer": chamfer.id, "size_mm": chamfer.size, "range_mm": [floor, round(ceiling, 2)]}
                )
    measured = {"checked": sum(len(piece.chamfers) for piece in _pieces(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处倒角尺寸超范围", measured, {"offenders": offenders})
    return _ok("倒角尺寸合格", measured)


def opening_area_ratio(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """开孔面积占比过大时提示强度与崩边风险（warning）。"""
    limit = float(rule.threshold)
    offenders = []
    worst = 0.0
    for piece in _pieces(ctx):
        ratio = piece.openings_area_mm2 / (piece.width * piece.height) if piece.width and piece.height else 0.0
        worst = max(worst, ratio)
        if ratio > limit + TOL:
            offenders.append({"piece": piece.id, "ratio": round(ratio, 3), "limit": limit})
    measured = {"max_ratio": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的开孔面积占比超过 {limit:.0%}", measured, {"offenders": offenders})
    return _ok("开孔面积占比合理", measured)


def blade_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """锯片/水刀刀缝必须在设备范围内。"""
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["blade_kerf_mm"])
    measured = {"blade_kerf_mm": kerf, "range_mm": [low, high]}
    if kerf + TOL < low or kerf - TOL > high:
        return _bad(f"刀缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("刀缝在设备范围内", measured)


RULE_EVALUATORS = {
    "PIECE_SIZE_WITHIN_SLAB": piece_size,
    "THICKNESS_ALLOWED": thickness_allowed,
    "OPENING_EDGE_DISTANCE": opening_edge_distance,
    "OPENING_GAP_MIN": opening_gap,
    "HOLE_DIAMETER_MIN": hole_diameter,
    "EDGE_PROFILE_THICKNESS": edge_profile_thickness,
    "CHAMFER_SIZE": chamfer_size,
    "OPENING_AREA_RATIO": opening_area_ratio,
    "BLADE_KERF_RANGE": blade_kerf,
}
