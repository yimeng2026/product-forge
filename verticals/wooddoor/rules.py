"""木门/定制门可加工性规则的评估器。"""

from __future__ import annotations

from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import CATEGORY_SPEC, CLASS_THICKNESS, Item, hole_edge_distance

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _by_id(item: Item):
    return {part.id: part for part in item.parts}


def thickness_match(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """门厚必须落在该品类类别的常备窗口。"""
    table: Mapping[str, Sequence[float]] = rule.threshold
    offenders = []
    seen: dict[str, set[float]] = {}
    for item in _items(ctx):
        cls = CATEGORY_SPEC[item.category]["class"]
        allowed = [float(value) for value in table.get(cls, [])]
        seen.setdefault(cls, set()).add(item.thickness)
        if not any(abs(item.thickness - value) <= TOL for value in allowed):
            offenders.append({"item": item.id, "class": cls, "thickness_mm": item.thickness, "allowed_mm": allowed})
    measured = {cls: sorted(values) for cls, values in seen.items()}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的门厚与品类不匹配", measured, {"offenders": offenders})
    return _ok("门厚与品类匹配", measured)


def door_gap(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """门缝必须在安装可调的范围内。"""
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    gap = float(ctx.design["process"]["door_gap_mm"])
    measured = {"door_gap_mm": gap, "range_mm": [low, high]}
    if gap + TOL < low or gap - TOL > high:
        return _bad(f"门缝 {gap:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("门缝在安装可调范围内", measured)


def hardware_hole_margin(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """五金孔的边距、孔径与孔间距下限。"""
    min_margin = float(rule.threshold["min_mm"])
    min_diameter = float(rule.threshold["min_diameter_mm"])
    min_spacing = float(rule.threshold["min_spacing_mm"])
    offenders = []
    worst_margin = None
    worst_spacing = None
    for item in _items(ctx):
        parts = _by_id(item)
        for hole in item.holes:
            distance = hole_edge_distance(hole, parts[hole.part_id])
            worst_margin = distance if worst_margin is None else min(worst_margin, distance)
            if distance + TOL < min_margin:
                offenders.append({"item": item.id, "hole": hole.id, "issue": "边距不足", "distance_mm": round(distance, 2)})
            if hole.diameter + TOL < min_diameter:
                offenders.append({"item": item.id, "hole": hole.id, "issue": "孔径过小", "diameter_mm": hole.diameter})
        for part in item.parts:
            holes = [hole for hole in item.holes if hole.part_id == part.id]
            for index, first in enumerate(holes):
                for second in holes[index + 1 :]:
                    spacing = ((first.x - second.x) ** 2 + (first.y - second.y) ** 2) ** 0.5
                    worst_spacing = spacing if worst_spacing is None else min(worst_spacing, spacing)
                    if spacing + TOL < min_spacing:
                        offenders.append({"item": item.id, "holes": [first.id, second.id], "issue": "孔间距过小", "spacing_mm": round(spacing, 2)})
    measured = {
        "min_edge_mm": round(worst_margin, 2) if worst_margin is not None else None,
        "min_spacing_mm": round(worst_spacing, 2) if worst_spacing is not None else None,
    }
    if offenders:
        return _bad(f"{len(offenders)} 处五金孔位不合格", measured, {"offenders": offenders[:20]})
    return _ok("五金孔位与边距合格", measured)


def hinge_count(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """铰链数量随门高增加；无铰链品类必须为 0。"""
    long_height = float(rule.threshold["long_height_mm"])
    medium_height = float(rule.threshold["medium_height_mm"])
    long_count = int(rule.threshold["long"])
    medium_count = int(rule.threshold["medium"])
    short_count = int(rule.threshold["short"])
    offenders = []
    counts = []
    for item in _items(ctx):
        spec = CATEGORY_SPEC[item.category]
        if spec.get("hinged"):
            required = long_count if item.height >= long_height else medium_count if item.height >= medium_height else short_count
            counts.append({"item": item.id, "hinges": item.hinge_count, "required": required})
            if item.hinge_count < required:
                offenders.append({"item": item.id, "issue": "铰链数量不足", "hinges": item.hinge_count, "required": required})
        elif item.hinge_count:
            offenders.append({"item": item.id, "issue": "该品类不应有铰链", "hinges": item.hinge_count})
    if offenders:
        return _bad(f"{len(offenders)} 种单件的铰链数量不合格", {"items": counts}, {"offenders": offenders})
    return _ok("铰链数量满足门高要求", {"items": counts})


def edge_band_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """封边条厚度与修边余量必须在工艺窗口内。"""
    low = float(rule.threshold["min_mm"])
    high = float(rule.threshold["max_mm"])
    ratio = float(rule.threshold["max_ratio"])
    trim_low = float(rule.threshold["trim_min_mm"])
    trim_high = float(rule.threshold["trim_max_mm"])
    trim = float(ctx.design["process"]["edge_trim_mm"])
    offenders = []
    measured = {"edge_band_range_mm": [low, high], "edge_trim_mm": trim}
    if trim + TOL < trim_low or trim - TOL > trim_high:
        offenders.append({"issue": "修边余量超出范围", "edge_trim_mm": trim, "range_mm": [trim_low, trim_high]})
    for item in _items(ctx):
        if item.edge_band + TOL < low or item.edge_band - TOL > high:
            offenders.append({"item": item.id, "issue": "封边条厚度超出范围", "edge_band_mm": item.edge_band})
        if item.edge_band > ratio * item.thickness + TOL:
            offenders.append(
                {"item": item.id, "issue": "封边条相对门厚过厚", "edge_band_mm": item.edge_band, "max_mm": round(ratio * item.thickness, 2)}
            )
    if offenders:
        return _bad(f"{len(offenders)} 处封边规格不合格", measured, {"offenders": offenders})
    return _ok("封边条厚度与修边余量合格", measured)


def edge_required(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """外露边必须封边：门板左右两侧，柜门四边，门套立梃两侧。"""
    table: Mapping[str, Sequence[str]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        cls = CATEGORY_SPEC[item.category]["class"]
        missing = [side for side in table.get(cls, []) if side not in item.edge_sides]
        if missing:
            offenders.append({"item": item.id, "class": cls, "missing": missing})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 种单件缺少必要的封边边", measured, {"offenders": offenders})
    return _ok("外露边均已封边", measured)


def warp_limit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """门板高厚比限制，避免细长门板翘曲；门套型材不按门板计算。"""
    limit = float(rule.threshold["slenderness"])
    offenders = []
    worst = None
    for item in _items(ctx):
        if CATEGORY_SPEC[item.category].get("multi_part"):
            continue
        ratio = max(item.width, item.height) / item.thickness
        worst = ratio if worst is None else max(worst, ratio)
        if ratio > limit + TOL:
            offenders.append({"item": item.id, "slenderness": round(ratio, 2), "limit": limit})
    measured = {"max_slenderness": round(worst, 2) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种门板高厚比超过 {limit:g}", measured, {"offenders": offenders})
    return _ok("门板高厚比在抗翘曲范围内", measured)


def fire_core(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """防火门必须使用合规芯材，并给面板留出足够的蒙皮厚度。"""
    kinds = [str(value) for value in rule.threshold["kinds"]]
    min_thickness = float(rule.threshold["min_thickness_mm"])
    min_density = float(rule.threshold["min_density_kg_m3"])
    skin = float(rule.threshold["skin_mm"])
    offenders = []
    for item in _items(ctx):
        if item.category != "fire_door":
            continue
        if item.core is None:
            offenders.append({"item": item.id, "issue": "缺少芯材"})
            continue
        if item.core.kind not in kinds:
            offenders.append({"item": item.id, "issue": "芯材种类不合规", "kind": item.core.kind})
        if item.core.thickness + TOL < min_thickness:
            offenders.append({"item": item.id, "issue": "芯材过薄", "thickness_mm": item.core.thickness})
        if item.core.thickness > item.thickness - skin + TOL:
            offenders.append({"item": item.id, "issue": "芯材过厚，蒙皮不足", "thickness_mm": item.core.thickness})
        if item.core.density + TOL < min_density:
            offenders.append({"item": item.id, "issue": "芯材密度不足", "density_kg_m3": item.core.density})
    if offenders:
        return _bad(f"{len(offenders)} 处防火门芯材不合格", {"checked": len(_items(ctx))}, {"offenders": offenders})
    return _ok("防火门芯材合格", {"checked": len(_items(ctx))})


def glass_safety(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """玻璃门必须使用安全厚度，开洞面积与边距受限。"""
    min_thickness = float(rule.threshold["min_thickness_mm"])
    max_ratio = float(rule.threshold["max_area_ratio"])
    min_edge = float(rule.threshold["min_edge_mm"])
    offenders = []
    for item in _items(ctx):
        if item.category != "glass_door":
            continue
        if item.glass is None:
            offenders.append({"item": item.id, "issue": "缺少玻璃参数"})
            continue
        glass = item.glass
        if glass.thickness + TOL < min_thickness:
            offenders.append({"item": item.id, "issue": "玻璃厚度不足", "thickness_mm": glass.thickness})
        ratio = glass.area_m2 / item.flat_area_m2 if item.flat_area_m2 else 1.0
        if ratio > max_ratio + TOL:
            offenders.append({"item": item.id, "issue": "玻璃面积占比过大", "ratio": round(ratio, 3)})
        if min((item.width - glass.width) / 2.0, (item.height - glass.height) / 2.0) + TOL < min_edge:
            offenders.append({"item": item.id, "issue": "玻璃开洞边距不足"})
    if offenders:
        return _bad(f"{len(offenders)} 处玻璃门安全参数不合格", {"checked": len(_items(ctx))}, {"offenders": offenders})
    return _ok("玻璃门安全厚度与开洞合格", {"checked": len(_items(ctx))})


def louver_pitch(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """百叶槽的节距、槽宽与槽长必须满足通风与结构要求。"""
    min_pitch = float(rule.threshold["min_pitch_mm"])
    max_pitch = float(rule.threshold["max_pitch_mm"])
    min_slot = float(rule.threshold["min_slot_mm"])
    max_slot = float(rule.threshold["max_slot_mm"])
    clearance = float(rule.threshold["pitch_clearance_mm"])
    offenders = []
    for item in _items(ctx):
        if item.category != "louver_door":
            continue
        if item.louver is None:
            offenders.append({"item": item.id, "issue": "缺少百叶参数"})
            continue
        louver = item.louver
        if louver.slot_pitch + TOL < min_pitch or louver.slot_pitch - TOL > max_pitch:
            offenders.append({"item": item.id, "issue": "槽间距超出范围", "pitch_mm": louver.slot_pitch})
        if louver.slot_width + TOL < min_slot or louver.slot_width - TOL > max_slot:
            offenders.append({"item": item.id, "issue": "槽宽超出范围", "width_mm": louver.slot_width})
        if louver.slot_pitch + TOL < louver.slot_width + clearance:
            offenders.append({"item": item.id, "issue": "槽间距不足以留出叶片", "pitch_mm": louver.slot_pitch})
        if louver.slot_length > item.width - 100 + TOL:
            offenders.append({"item": item.id, "issue": "槽长超出安全边距", "length_mm": louver.slot_length})
        if louver.span_mm > item.height - 200 + TOL:
            offenders.append({"item": item.id, "issue": "百叶总高超出安全边距", "span_mm": round(louver.span_mm, 1)})
    if offenders:
        return _bad(f"{len(offenders)} 处百叶槽参数不合格", {"checked": len(_items(ctx))}, {"offenders": offenders})
    return _ok("百叶槽间距与槽宽合格", {"checked": len(_items(ctx))})


def door_size_limit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """门件尺寸与每个下料部件都必须放得进标准板材（允许旋转 90°）。"""
    max_width = float(rule.threshold["max_width_mm"])
    max_height = float(rule.threshold["max_height_mm"])
    offenders = []
    for item in _items(ctx):
        if item.width > max_width + TOL or item.height > max_height + TOL:
            offenders.append({"item": item.id, "issue": "洞口/门板尺寸超限", "size_mm": [item.width, item.height]})
        for part in item.parts:
            fits_a = part.length <= item.material.sheet_length + TOL and part.width <= item.material.sheet_width + TOL
            fits_b = part.length <= item.material.sheet_width + TOL and part.width <= item.material.sheet_length + TOL
            if not (fits_a or fits_b):
                offenders.append({"item": item.id, "part": part.key, "issue": "部件放不进板材", "size_mm": [part.length, part.width]})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处尺寸超限", measured, {"offenders": offenders})
    return _ok("门件尺寸与下料部件均放得进板材", measured)


def paint_area_limit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """双面饰面面积不得超过展开面积的规定倍数。"""
    ratio = float(rule.threshold["ratio"])
    offenders = []
    worst = None
    for item in _items(ctx):
        value = item.paint_area_m2 / item.flat_area_m2 if item.flat_area_m2 else 0.0
        worst = value if worst is None else max(worst, value)
        if value > ratio + TOL:
            offenders.append({"item": item.id, "ratio": round(value, 3), "limit": ratio})
    measured = {"max_ratio": round(worst, 3) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种单件的饰面面积超过面积倍数", measured, {"offenders": offenders})
    return _ok("饰面面积在双面范围内", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if spacing + TOL < low or spacing - TOL > high:
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


def saw_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["saw_kerf_mm"])
    measured = {"saw_kerf_mm": kerf, "range_mm": [low, high]}
    if kerf + TOL < low or kerf - TOL > high:
        return _bad(f"锯缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("锯缝在设备范围内", measured)


RULE_EVALUATORS = {
    "DOOR_THICKNESS_MATCH": thickness_match,
    "DOOR_GAP_RANGE": door_gap,
    "HARDWARE_HOLE_MARGIN": hardware_hole_margin,
    "HINGE_COUNT": hinge_count,
    "EDGE_BAND_SPEC": edge_band_spec,
    "EDGE_REQUIRED": edge_required,
    "WARP_LIMIT": warp_limit,
    "FIRE_CORE": fire_core,
    "GLASS_SAFETY": glass_safety,
    "LOUVER_PITCH": louver_pitch,
    "DOOR_SIZE_LIMIT": door_size_limit,
    "PAINT_AREA_LIMIT": paint_area_limit,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "SAW_KERF_RANGE": saw_kerf,
}
