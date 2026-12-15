"""包装/纸箱可制造性规则的评估器。"""

from __future__ import annotations

from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import ECT_KN_PER_M, Item
from .process import crease_offsets

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def blank_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """展开尺寸必须放得进纸板（允许旋转 90°）。"""
    slack = float(rule.threshold)
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        length, width = item.material.sheet_length, item.material.sheet_width
        fits_a = item.blank_width <= length + slack + TOL and item.blank_height <= width + slack + TOL
        fits_b = item.blank_width <= width + slack + TOL and item.blank_height <= length + slack + TOL
        if fits_a or fits_b:
            continue
        overrun = min(
            max(item.blank_width - length, item.blank_height - width),
            max(item.blank_width - width, item.blank_height - length),
        )
        worst = max(worst, overrun)
        offenders.append({"item": item.id, "blank_mm": [round(item.blank_width, 1), round(item.blank_height, 1)], "overrun_mm": round(overrun, 1)})
    measured = {"max_overrun_mm": round(worst, 1)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的展开尺寸超出纸板", measured, {"offenders": offenders})
    return _ok("全部展开尺寸放得进对应纸板", measured)


def paper_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    ranges: Mapping[str, Sequence[float]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        bounds = ranges.get(item.material.kind)
        if not bounds or len(bounds) != 2:
            offenders.append({"item": item.id, "kind": item.material.kind, "issue": "规则未定义该纸种"})
            continue
        low, high = float(bounds[0]), float(bounds[1])
        if item.material.thickness + TOL < low or item.material.thickness - TOL > high:
            offenders.append({"item": item.id, "thickness_mm": item.material.thickness, "range_mm": [low, high]})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的纸厚超出纸种范围", measured, {"offenders": offenders})
    return _ok("纸厚在纸种允许范围内", measured)


def grammage(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    ranges: Mapping[str, Sequence[float]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        bounds = ranges.get(item.material.kind)
        if not bounds or len(bounds) != 2:
            offenders.append({"item": item.id, "kind": item.material.kind, "issue": "规则未定义该纸种"})
            continue
        low, high = float(bounds[0]), float(bounds[1])
        if item.material.grammage + TOL < low or item.material.grammage - TOL > high:
            offenders.append({"item": item.id, "grammage": item.material.grammage, "range": [low, high]})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的克重超出纸种范围", measured, {"offenders": offenders})
    return _ok("克重与纸种匹配", measured)


def crease_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """同向压痕线之间的净距不得小于阈值，否则压痕会连成一片。"""
    limit = float(rule.threshold)
    offenders = []
    worst = None
    for item in _items(ctx):
        for orientation in ("v", "h"):
            offsets = crease_offsets(item, orientation)
            for previous, current in zip(offsets, offsets[1:]):
                gap = current - previous
                worst = gap if worst is None else min(worst, gap)
                if gap + TOL < limit:
                    offenders.append({"item": item.id, "orientation": orientation, "gap_mm": round(gap, 2), "required_mm": limit})
    measured = {"min_gap_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 处压痕间距小于 {limit:g} mm", measured, {"offenders": offenders})
    return _ok("压痕线间距合格", measured)


def crease_width(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """压痕宽度应为板厚的 1.5–3 倍；过窄压不透，过宽会把纸压塌。"""
    low_factor = float(rule.threshold.get("min_factor", 1.5))
    high_factor = float(rule.threshold.get("max_factor", 3.0))
    offenders = []
    worst = None
    for item in _items(ctx):
        if not item.creases:
            continue
        low = low_factor * item.material.thickness
        high = high_factor * item.material.thickness
        margin = min(item.crease_width - low, high - item.crease_width)
        worst = margin if worst is None else min(worst, margin)
        if item.crease_width + TOL < low or item.crease_width - TOL > high:
            offenders.append({"item": item.id, "crease_width_mm": item.crease_width, "range_mm": [round(low, 2), round(high, 2)]})
    measured = {"min_margin_mm": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的压痕宽度与纸厚不匹配", measured, {"offenders": offenders})
    return _ok("压痕宽度与纸厚匹配", measured)


def die_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["die_kerf_mm"])
    measured = {"die_kerf_mm": kerf, "range_mm": [low, high]}
    if kerf + TOL < low or kerf - TOL > high:
        return _bad(f"模切刀缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("模切刀缝在工艺窗口内", measured)


def print_bleed(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold.get("min", 2.0))
    high = float(rule.threshold.get("max", 8.0))
    offenders = []
    for item in _items(ctx):
        if item.print_colors <= 0 or item.print_area_m2 <= 0:
            continue
        if item.bleed + TOL < low or item.bleed - TOL > high:
            offenders.append({"item": item.id, "bleed_mm": item.bleed, "range_mm": [low, high]})
    measured = {"checked": sum(1 for item in _items(ctx) if item.print_colors > 0)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的印刷出血不在 [{low:g}, {high:g}] mm", measured, {"offenders": offenders})
    return _ok("印刷出血满足模切公差", measured)


def glue_tab(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    limit = float(rule.threshold)
    offenders = []
    for item in _items(ctx):
        if item.glue_length_mm <= 0:
            continue
        if item.glue_tab + TOL < limit:
            offenders.append({"item": item.id, "glue_tab_mm": item.glue_tab, "required_mm": limit})
    measured = {"checked": sum(1 for item in _items(ctx) if item.glue_length_mm > 0)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的粘口宽度小于 {limit:g} mm", measured, {"offenders": offenders})
    return _ok("粘口宽度足够上胶", measured)


def flute_category(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    allowed: Mapping[str, Sequence[str]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        flutes = allowed.get(item.category)
        current = item.material.flute or "none"
        if flutes is None:
            offenders.append({"item": item.id, "category": item.category, "issue": "规则未定义该品类"})
        elif current not in flutes:
            offenders.append({"item": item.id, "category": item.category, "flute": current, "allowed": list(flutes)})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的楞型与品类不匹配", measured, {"offenders": offenders})
    return _ok("楞型与品类匹配", measured)


def flute_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """按边压强度估算纸箱承重，实际堆码载荷不得超过估算值。"""
    ect = {key: float(value) for key, value in (rule.threshold.get("ect") or ECT_KN_PER_M).items()}
    factor = float(rule.threshold.get("safety_factor", 0.04))
    offenders = []
    tightest = None
    for item in _items(ctx):
        if not item.material.flute or item.load_kg <= 0:
            continue
        capacity = item.load_capacity_kg(ect, factor)
        margin = capacity - item.load_kg
        tightest = margin if tightest is None else min(tightest, margin)
        if margin + TOL < 0:
            offenders.append(
                {"item": item.id, "flute": item.material.flute, "load_kg": item.load_kg, "capacity_kg": round(capacity, 2)}
            )
    measured = {"min_margin_kg": round(tightest, 2) if tightest is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的堆码载荷超过楞型承重估算", measured, {"offenders": offenders})
    return _ok("堆码载荷在楞型承重范围内", measured)


def print_area(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """印刷面积不得超过展开面积。"""
    slack = float(rule.threshold)
    offenders = []
    for item in _items(ctx):
        if item.print_colors <= 0:
            continue
        if item.print_area_m2 - TOL > item.blank_area_m2 + slack:
            offenders.append(
                {"item": item.id, "print_area_m2": item.print_area_m2, "blank_area_m2": round(item.blank_area_m2, 6)}
            )
    measured = {"checked": sum(1 for item in _items(ctx) if item.print_colors > 0)}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的印刷面积超过展开面积", measured, {"offenders": offenders})
    return _ok("印刷面积不超过展开面积", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


RULE_EVALUATORS = {
    "BLANK_SIZE_WITHIN_SHEET": blank_size,
    "PAPER_THICKNESS_RANGE": paper_thickness,
    "GRAMMAGE_RANGE": grammage,
    "CREASE_SPACING_MIN": crease_spacing,
    "CREASE_WIDTH_MATCH": crease_width,
    "DIE_KERF_RANGE": die_kerf,
    "PRINT_BLEED_MIN": print_bleed,
    "GLUE_TAB_WIDTH": glue_tab,
    "FLUTE_CATEGORY": flute_category,
    "FLUTE_LOAD_CAPACITY": flute_load,
    "PRINT_AREA_FITS": print_area,
    "SHEET_SPACING_RANGE": sheet_spacing,
}
