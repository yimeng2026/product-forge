"""酒店家具可加工性规则的评估器。"""

from __future__ import annotations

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


def fire_rating(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """阻燃等级：牌号与声明等级必须一致，柜体可见件至少 B1。"""
    ratings: Mapping[str, str] = rule.threshold["ratings"]
    acceptable = [str(value) for value in rule.threshold["acceptable"]]
    offenders = []
    for item in _items(ctx):
        for material in item.materials.values():
            expected = ratings.get(material.kind)
            if expected is not None and material.fire_rating != expected:
                offenders.append(
                    {
                        "item": item.id,
                        "material": material.id,
                        "issue": "阻燃等级声明与牌号不符",
                        "declared": material.fire_rating,
                        "expected": expected,
                    }
                )
            if material.fire_rating not in acceptable:
                offenders.append(
                    {"item": item.id, "material": material.id, "issue": "阻燃等级不满足客房家具要求", "rating": material.fire_rating}
                )
    measured = {"checked": len(_items(ctx)), "acceptable": acceptable}
    if offenders:
        return _bad(f"{len(offenders)} 处阻燃等级不合格", measured, {"offenders": offenders[:20]})
    return _ok("材料阻燃等级与牌号一致且达到 B1 以上", measured)


def abrasion_class(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """耐磨转数与耐污等级：按品类取最低要求。"""
    min_cycles: Mapping[str, int] = rule.threshold["min_cycles"]
    min_stain: Mapping[str, int] = rule.threshold["min_stain_grade"]
    offenders = []
    worst = None
    for item in _items(ctx):
        cycles = int(min_cycles.get(item.category, 0))
        grade = int(min_stain.get(item.category, 1))
        if item.abrasion_cycles < cycles:
            offenders.append(
                {"item": item.id, "issue": "耐磨转数不足", "cycles": item.abrasion_cycles, "required": cycles}
            )
        if item.stain_grade < grade:
            offenders.append({"item": item.id, "issue": "耐污等级不足", "grade": item.stain_grade, "required": grade})
        utilisation = item.abrasion_cycles / cycles if cycles else 0.0
        worst = utilisation if worst is None else max(worst, utilisation)
    measured = {"max_abrasion_utilisation": round(worst, 3) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 处耐磨或耐污不合格", measured, {"offenders": offenders})
    return _ok("耐磨转数与耐污等级满足品类要求", measured)


def room_dimension(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """客房家具外形窗口：衣柜深度、床头柜宽高、书桌高、电视柜台面高、行李架高。"""
    table: Mapping[str, Mapping[str, float]] = rule.threshold
    offenders = []
    for item in _items(ctx):
        limits = table.get(item.category, {})
        for name, value in (("width", item.width), ("height", item.height), ("depth", item.depth)):
            minimum = limits.get(f"min_{name}_mm")
            if minimum is not None and value + TOL < float(minimum):
                offenders.append({"item": item.id, "issue": f"{name} 小于下限", "value_mm": value, "min_mm": float(minimum)})
            maximum = limits.get(f"max_{name}_mm")
            if maximum is not None and value - TOL > float(maximum):
                offenders.append({"item": item.id, "issue": f"{name} 超过上限", "value_mm": value, "max_mm": float(maximum)})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处客房尺寸超出窗口", measured, {"offenders": offenders})
    return _ok("客房家具外形尺寸均在允许窗口内", measured)


def luggage_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """行李架承重：简支梁挠度不超过 L/300，按挠度反算承载不低于 50 kg。"""
    min_load = float(rule.threshold["min_load_kg"])
    divisor = float(rule.threshold["deflection_divisor"])
    offenders = []
    worst = 0.0
    checked = 0
    for item in _items(ctx):
        rack = item.rack
        if rack is None:
            continue
        checked += 1
        limit = rack.span / divisor
        ratio = rack.deflection / limit if limit else float("inf")
        worst = max(worst, ratio)
        if rack.deflection - TOL > limit:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "承重管挠度超限",
                    "deflection_mm": round(rack.deflection, 3),
                    "limit_mm": round(limit, 3),
                    "rated_load_kg": rack.rated_load_kg,
                }
            )
        if rack.capacity_kg + TOL < min_load:
            offenders.append(
                {"item": item.id, "issue": "行李架承载不足", "capacity_kg": round(rack.capacity_kg, 2), "required_kg": min_load}
            )
        if rack.rated_load_kg - TOL > rack.capacity_kg:
            offenders.append(
                {"item": item.id, "issue": "额定载荷超过承载能力", "rated_load_kg": rack.rated_load_kg, "capacity_kg": round(rack.capacity_kg, 2)}
            )
    measured = {"checked": checked, "max_deflection_ratio": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 处行李架承重不合格", measured, {"offenders": offenders})
    return _ok("行李架挠度与承载均合格", measured)


def vanity_waterproof(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """洗手台防水：人造石厚度、挡水高度、盆孔边距与开孔占比。"""
    min_thickness = float(rule.threshold["min_top_thickness_mm"])
    min_backsplash = float(rule.threshold["min_backsplash_mm"])
    min_margin = float(rule.threshold["min_basin_margin_mm"])
    max_ratio = float(rule.threshold["max_area_ratio"])
    offenders = []
    checked = 0
    worst_margin = None
    worst_ratio = 0.0
    for item in _items(ctx):
        if item.basin is None:
            continue
        checked += 1
        if item.top is None or item.top.thickness + TOL < min_thickness:
            offenders.append(
                {"item": item.id, "issue": "台面人造石过薄", "thickness_mm": item.top.thickness if item.top else 0.0}
            )
        backsplash = item.part("backsplash")
        if backsplash is None:
            offenders.append({"item": item.id, "issue": "洗手台缺少后挡水"})
        elif backsplash.width + TOL < min_backsplash:
            offenders.append({"item": item.id, "issue": "挡水高度不足", "height_mm": backsplash.width})
        margin = item.basin_margin_mm
        worst_margin = margin if worst_margin is None else min(worst_margin, margin)
        if margin + TOL < min_margin:
            offenders.append({"item": item.id, "issue": "盆孔离台面边过近", "margin_mm": round(margin, 2)})
        ratio = item.basin_area_ratio
        worst_ratio = max(worst_ratio, ratio)
        if ratio - TOL > max_ratio:
            offenders.append({"item": item.id, "issue": "盆孔面积占比过大", "ratio": round(ratio, 4), "limit": max_ratio})
    measured = {
        "checked": checked,
        "min_basin_margin_mm": round(worst_margin, 2) if worst_margin is not None else None,
        "max_opening_ratio": round(worst_ratio, 4),
    }
    if offenders:
        return _bad(f"{len(offenders)} 处洗手台防水不合格", measured, {"offenders": offenders})
    return _ok("台面厚度、挡水与盆孔参数满足防水要求", measured)


def hardware_config(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """五金配置：铰链数按门高、滑轨不短于抽屉深、拉手孔距为标准值。"""
    pitches = [float(value) for value in rule.threshold["handle_pitch_mm"]]
    offenders = []
    for item in _items(ctx):
        required = item.required_hinge_count
        if item.hinge_count < required:
            offenders.append(
                {"item": item.id, "issue": "铰链数量不足", "hinges": item.hinge_count, "required": required}
            )
        if item.drawer_count and item.slide_length + TOL < item.drawer_depth_mm:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "滑轨短于抽屉深度",
                    "slide_length_mm": item.slide_length,
                    "drawer_depth_mm": round(item.drawer_depth_mm, 2),
                }
            )
        if not any(abs(item.handle_pitch - pitch) <= TOL for pitch in pitches):
            offenders.append({"item": item.id, "issue": "拉手孔距不是标准值", "handle_pitch_mm": item.handle_pitch, "allowed": pitches})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处五金配置不合格", measured, {"offenders": offenders})
    return _ok("铰链、滑轨与拉手孔距配置合格", measured)


def moisture_protection(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """防潮：柜体离地不小于 80 mm 或配防潮脚垫；洗手台柜体防潮等级不低于 W2。"""
    min_clearance = float(rule.threshold["min_clearance_mm"])
    vanity_classes = [str(value) for value in rule.threshold["vanity_moisture_class"]]
    offenders = []
    worst = None
    for item in _items(ctx):
        effective = item.ground_clearance
        worst = effective if worst is None else min(worst, effective)
        if effective + TOL < min_clearance and not item.moisture_pad:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "柜体离地不足且没有防潮脚垫",
                    "ground_clearance_mm": effective,
                    "required_mm": min_clearance,
                }
            )
        if item.category == "vanity" and item.moisture_class not in vanity_classes:
            offenders.append(
                {"item": item.id, "issue": "洗手台柜体防潮等级不足", "moisture_class": item.moisture_class, "allowed": vanity_classes}
            )
    measured = {"min_ground_clearance_mm": worst}
    if offenders:
        return _bad(f"{len(offenders)} 处防潮措施不合格", measured, {"offenders": offenders})
    return _ok("离地高度、防潮脚垫与防潮等级满足要求", measured)


def veneer_area(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """饰面面积：贴面面数按声明累加，面积占比在窗口内，门板必须双面贴面。"""
    min_ratio = float(rule.threshold["min_ratio"])
    max_ratio = float(rule.threshold["max_ratio"])
    door_faces = int(rule.threshold["door_faces"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        ratio = item.veneer_area_m2 / item.flat_area_m2 if item.flat_area_m2 else 0.0
        worst = max(worst, ratio)
        if ratio + TOL < min_ratio:
            offenders.append(
                {"item": item.id, "issue": "饰面面积占比过低", "ratio": round(ratio, 4), "min": min_ratio}
            )
        if ratio - TOL > max_ratio:
            offenders.append(
                {"item": item.id, "issue": "饰面面积占比过高", "ratio": round(ratio, 4), "max": max_ratio}
            )
        for part in item.parts:
            if part.key.startswith("door") and part.veneer_faces < door_faces:
                offenders.append(
                    {"item": item.id, "part": part.key, "issue": "门板未双面贴木饰面", "faces": part.veneer_faces}
                )
    measured = {"max_veneer_ratio": round(worst, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 处饰面面积不合格", measured, {"offenders": offenders[:20]})
    return _ok("饰面面积占比与门板贴面面数符合要求", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块下料部件都必须放得进 2440×1220 的标准板材（允许旋转）。"""
    sheet_length = float(rule.threshold["length_mm"])
    sheet_width = float(rule.threshold["width_mm"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        for part in item.parts:
            fitted = (
                part.length <= sheet_length + TOL and part.width <= sheet_width + TOL
            ) or (
                part.length <= sheet_width + TOL and part.width <= sheet_length + TOL
            )
            worst = max(worst, part.length, part.width)
            if not fitted:
                offenders.append(
                    {"item": item.id, "part": part.key, "issue": "部件放不进标准板材", "size_mm": [part.length, part.width]}
                )
    measured = {"max_part_mm": round(worst, 1)}
    if offenders:
        return _bad(f"{len(offenders)} 块部件放不进 2440×1220 板材", measured, {"offenders": offenders})
    return _ok("全部部件放得进 2440×1220 板材", measured)


def edge_band_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """封边条厚度工艺窗口 0.4–3.0 mm。"""
    low = float(rule.threshold["min_mm"])
    high = float(rule.threshold["max_mm"])
    offenders = []
    for item in _items(ctx):
        if item.edge_band + TOL < low or item.edge_band - TOL > high:
            offenders.append({"item": item.id, "issue": "封边条厚度超出范围", "edge_band_mm": item.edge_band, "range_mm": [low, high]})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处封边规格不合格", measured, {"offenders": offenders})
    return _ok("封边条厚度在 0.4–3.0 mm 内", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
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


def door_gap(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    gap = float(ctx.design["process"]["door_gap_mm"])
    measured = {"door_gap_mm": gap, "range_mm": [low, high]}
    if gap + TOL < low or gap - TOL > high:
        return _bad(f"门缝 {gap:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("门缝在 1.5–3.0 mm 内", measured)


def solid_surface_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """人造石台面厚度只能是 12 或 20 mm 的常备规格。"""
    allowed = [float(value) for value in rule.threshold["allowed_mm"]]
    offenders = []
    for item in _items(ctx):
        for part in item.parts:
            material = item.materials[part.material_id]
            if material.kind != "solid_surface":
                continue
            if not any(abs(material.thickness - value) <= TOL for value in allowed):
                offenders.append(
                    {
                        "item": item.id,
                        "material": material.id,
                        "issue": "人造石厚度不是常备规格",
                        "thickness_mm": material.thickness,
                        "allowed_mm": allowed,
                    }
                )
    measured = {"checked": len(_items(ctx)), "allowed_mm": allowed}
    if offenders:
        return _bad(f"{len(offenders)} 处人造石厚度不合格", measured, {"offenders": offenders})
    return _ok("人造石台面厚度为 12 或 20 mm", measured)


RULE_EVALUATORS = {
    "FIRE_RATING": fire_rating,
    "ABRASION_CLASS": abrasion_class,
    "ROOM_DIMENSION": room_dimension,
    "LUGGAGE_LOAD": luggage_load,
    "VANITY_WATERPROOF": vanity_waterproof,
    "HARDWARE_CONFIG": hardware_config,
    "MOISTURE_PROTECTION": moisture_protection,
    "VENEER_AREA": veneer_area,
    "SHEET_FIT": sheet_fit,
    "EDGE_BAND_SPEC": edge_band_spec,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "SAW_KERF_RANGE": saw_kerf,
    "DOOR_GAP_RANGE": door_gap,
    "SOLID_SURFACE_THICKNESS": solid_surface_thickness,
}
