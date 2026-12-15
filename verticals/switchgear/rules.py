"""电气成套/配电柜可加工性规则的评估器。"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import CATEGORY_SPEC, Item, Part, hole_edge_distance, ip_digit, required_supports

TOL = 1e-6
CUTOUT_CLEARANCE = 4.0


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _door(item: Item) -> Part | None:
    return item.part("front_door")


def _mount(item: Item) -> Part | None:
    for key in ("mounting_plate", "front_panel"):
        part = item.part(key)
        if part is not None:
            return part
    return None


def plate_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """柜体板厚必须是该牌号的常备规格；高柜必须用 2.0 mm 以上。"""
    table: Mapping[str, Sequence[float]] = rule.threshold["kinds"]
    tall_height = float(rule.threshold["tall_height_mm"])
    tall_min = float(rule.threshold["tall_min_thickness_mm"])
    offenders = []
    seen: dict[str, set[float]] = {}
    for item in _items(ctx):
        allowed = [float(value) for value in table.get(item.material.kind, [])]
        seen.setdefault(item.material.kind, set()).add(item.thickness)
        if not any(abs(item.thickness - value) <= TOL for value in allowed):
            offenders.append({"item": item.id, "kind": item.material.kind, "thickness_mm": item.thickness, "allowed_mm": allowed})
        if item.height + TOL >= tall_height and item.thickness + TOL < tall_min:
            offenders.append({"item": item.id, "issue": "高柜板厚不足", "height_mm": item.height, "thickness_mm": item.thickness})
    measured = {kind: sorted(values) for kind, values in seen.items()}
    if offenders:
        return _bad(f"{len(offenders)} 处柜体板厚不合格", measured, {"offenders": offenders})
    return _ok("柜体板厚与牌号、柜高匹配", measured)


def cabinet_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """柜体外形限值与单块板件是否放得进标准钢板。"""
    table: Mapping[str, Mapping[str, float]] = rule.threshold
    offenders = []
    worst = None
    for item in _items(ctx):
        limits = table.get(item.structure, {})
        for dim, value in (("width", item.width), ("height", item.height), ("depth", item.depth)):
            limit = float(limits.get(f"max_{dim}_mm", 0.0))
            if limit and value > limit + TOL:
                offenders.append({"item": item.id, "dimension": dim, "value_mm": value, "limit_mm": limit})
        for part in item.parts:
            fits_a = part.length <= item.material.sheet_length + TOL and part.width <= item.material.sheet_width + TOL
            fits_b = part.length <= item.material.sheet_width + TOL and part.width <= item.material.sheet_length + TOL
            if not (fits_a or fits_b):
                offenders.append({"item": item.id, "part": part.key, "issue": "板件放不进钢板", "size_mm": [part.length, part.width]})
            worst = max(worst or 0.0, part.length)
    measured = {"checked": len(_items(ctx)), "max_part_mm": round(worst, 1) if worst else None}
    if offenders:
        return _bad(f"{len(offenders)} 处柜体尺寸超限", measured, {"offenders": offenders})
    return _ok("柜体尺寸与板件均放得进标准钢板", measured)


def ip_rating(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """防护等级必须在品类允许范围内；门缝随第一位特征数字收紧，IP54 以上要密封条。"""
    allowed = [str(value) for value in rule.threshold["allowed"]]
    gap_table: Mapping[str, float] = rule.threshold["gap_limit_by_digit"]
    gasket_required = [str(value) for value in rule.threshold["gasket_required"]]
    gap = float(ctx.design["process"]["door_gap_mm"])
    offenders = []
    worst = None
    for item in _items(ctx):
        if item.ip_rating not in allowed:
            offenders.append({"item": item.id, "issue": "防护等级不在常用范围", "ip": item.ip_rating})
        if item.ip_rating not in CATEGORY_SPEC[item.category]["ips"]:
            offenders.append({"item": item.id, "issue": "该品类不允许此防护等级", "ip": item.ip_rating, "allowed": list(CATEGORY_SPEC[item.category]["ips"])})
        limit = float(gap_table.get(ip_digit(item.ip_rating), 99.0))
        worst = limit if worst is None else min(worst, limit)
        if gap - TOL > limit:
            offenders.append({"item": item.id, "issue": "门缝超出防护等级允许值", "door_gap_mm": gap, "limit_mm": limit})
        if item.ip_rating in gasket_required and not item.gasket:
            offenders.append({"item": item.id, "issue": "该防护等级必须配密封条", "ip": item.ip_rating})
    measured = {"door_gap_mm": gap, "min_gap_limit_mm": worst}
    if offenders:
        return _bad(f"{len(offenders)} 处防护等级不合格", measured, {"offenders": offenders})
    return _ok("防护等级与门缝、密封条匹配", measured)


def busbar_current(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """铜排电流密度与温升必须在自然对流允许范围内。"""
    max_density = float(rule.threshold["max_density_a_per_mm2"])
    max_rise = float(rule.threshold["max_temp_rise_k"])
    offenders = []
    peak_density = 0.0
    peak_rise = 0.0
    for item in _items(ctx):
        busbar = item.busbar
        peak_density = max(peak_density, busbar.current_density)
        peak_rise = max(peak_rise, busbar.temp_rise_k)
        if busbar.current_density - TOL > max_density:
            offenders.append(
                {"item": item.id, "issue": "电流密度过大", "density": round(busbar.current_density, 3), "limit": max_density}
            )
        if busbar.temp_rise_k - TOL > max_rise:
            offenders.append({"item": item.id, "issue": "温升超限", "rise_k": round(busbar.temp_rise_k, 2), "limit_k": max_rise})
    measured = {"max_density": round(peak_density, 3), "max_temp_rise_k": round(peak_rise, 2)}
    if offenders:
        return _bad(f"{len(offenders)} 处铜排载流量不合格", measured, {"offenders": offenders})
    return _ok("铜排电流密度与温升合格", measured)


def electrical_clearance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """按额定电压取电气间隙与爬电距离下限。"""
    bands: Sequence[Mapping[str, float]] = rule.threshold["bands"]
    offenders = []
    for item in _items(ctx):
        band = next((row for row in bands if item.voltage <= float(row["max_voltage_v"]) + TOL), None)
        if band is None:
            offenders.append({"item": item.id, "issue": "额定电压超出规则表范围", "voltage_v": item.voltage})
            continue
        clearance = float(band["clearance_mm"])
        creepage = float(band["creepage_mm"])
        if item.clearance_mm + TOL < clearance:
            offenders.append({"item": item.id, "issue": "电气间隙不足", "clearance_mm": item.clearance_mm, "required_mm": clearance})
        if item.creepage_mm + TOL < creepage:
            offenders.append({"item": item.id, "issue": "爬电距离不足", "creepage_mm": item.creepage_mm, "required_mm": creepage})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处电气间隙或爬电距离不合格", measured, {"offenders": offenders})
    return _ok("电气间隙与爬电距离满足电压等级", measured)


def _pair_gap(first, second) -> float:
    dx = max(first.x - (second.x + second.width), second.x - (first.x + first.width), 0.0)
    dy = max(first.y - (second.y + second.height), second.y - (first.y + first.height), 0.0)
    return max(dx, dy)


def component_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """元件之间的安装间距、元件到安装面边缘的净距、孔到板边的净距。"""
    min_gap = float(rule.threshold["min_gap_mm"])
    min_edge = float(rule.threshold["min_edge_mm"])
    min_hole = float(rule.threshold["min_hole_margin_mm"])
    offenders = []
    worst_gap = None
    worst_edge = None
    worst_hole = None
    for item in _items(ctx):
        surfaces = {"door": _door(item), "plate": _mount(item)}
        for surface_name, surface in surfaces.items():
            if surface is None:
                continue
            group = [component for component in item.components if component.mounted_on == surface_name]
            for index, first in enumerate(group):
                edge = min(first.x, first.y, surface.length - (first.x + first.width), surface.width - (first.y + first.height))
                worst_edge = edge if worst_edge is None else min(worst_edge, edge)
                if edge + TOL < min_edge:
                    offenders.append({"item": item.id, "component": first.id, "issue": "元件离安装面边缘过近", "edge_mm": round(edge, 2)})
                for second in group[index + 1 :]:
                    gap = _pair_gap(first, second)
                    worst_gap = gap if worst_gap is None else min(worst_gap, gap)
                    if gap + TOL < min_gap:
                        offenders.append(
                            {"item": item.id, "components": [first.id, second.id], "issue": "元件间距过小", "gap_mm": round(gap, 2)}
                        )
        parts = {part.id: part for part in item.parts}
        for hole in item.holes:
            distance = hole_edge_distance(hole, parts[hole.part_id])
            worst_hole = distance if worst_hole is None else min(worst_hole, distance)
            if distance + TOL < min_hole:
                offenders.append({"item": item.id, "hole": hole.id, "issue": "孔到板边过近", "margin_mm": round(distance, 2)})
    measured = {
        "min_component_gap_mm": round(worst_gap, 2) if worst_gap is not None else None,
        "min_component_edge_mm": round(worst_edge, 2) if worst_edge is not None else None,
        "min_hole_margin_mm": round(worst_hole, 2) if worst_hole is not None else None,
    }
    if offenders:
        return _bad(f"{len(offenders)} 处元件间距或孔边距不合格", measured, {"offenders": offenders[:20]})
    return _ok("元件间距、安装边距与孔边距合格", measured)


def door_cutout(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """门板开孔：开孔到门边净距、开孔之间净距、开孔总面积占比。"""
    min_margin = float(rule.threshold["min_margin_mm"])
    max_ratio = float(rule.threshold["max_area_ratio"])
    min_gap = float(rule.threshold["min_cutout_gap_mm"])
    offenders = []
    worst_ratio = 0.0
    for item in _items(ctx):
        door = _door(item)
        if door is None:
            continue
        group = [component for component in item.components if component.mounted_on == "door"]
        rects = []
        for component in group:
            x0 = component.x - CUTOUT_CLEARANCE
            y0 = component.y - CUTOUT_CLEARANCE
            x1 = component.x + component.width + CUTOUT_CLEARANCE
            y1 = component.y + component.height + CUTOUT_CLEARANCE
            margin = min(x0, y0, door.length - x1, door.width - y1)
            if margin + TOL < min_margin:
                offenders.append({"item": item.id, "component": component.id, "issue": "开孔离门边过近", "margin_mm": round(margin, 2)})
            rects.append((component.id, x0, y0, x1, y1))
        for index, (first_id, ax0, ay0, ax1, ay1) in enumerate(rects):
            for second_id, bx0, by0, bx1, by1 in rects[index + 1 :]:
                dx = max(ax0 - bx1, bx0 - ax1, 0.0)
                dy = max(ay0 - by1, by0 - ay1, 0.0)
                if max(dx, dy) + TOL < min_gap:
                    offenders.append({"item": item.id, "components": [first_id, second_id], "issue": "开孔之间过近"})
        area = sum(component.cutout_area_m2 for component in group)
        ratio = area / door.area_m2 if door.area_m2 else 0.0
        worst_ratio = max(worst_ratio, ratio)
        if ratio - TOL > max_ratio:
            offenders.append({"item": item.id, "issue": "门板开孔面积占比过大", "ratio": round(ratio, 3), "limit": max_ratio})
    measured = {"max_cutout_ratio": round(worst_ratio, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 处门板开孔不合格", measured, {"offenders": offenders})
    return _ok("门板开孔边距、净距与面积占比合格", measured)


def thermal_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """柜内总发热量不得超过柜体自然散热加风机强制散热的允许值。"""
    coefficient = float(rule.threshold["heat_transfer_w_per_m2k"])
    rise = float(rule.threshold["allowed_rise_k"])
    fan_watts = float(rule.threshold["fan_watts"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        allowed = coefficient * item.enclosure_surface_m2 * rise + fan_watts * item.fan_count
        utilisation = item.heat_load_w / allowed if allowed else math.inf
        worst = max(worst, utilisation)
        if item.heat_load_w - TOL > allowed:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "柜内发热超过散热能力",
                    "heat_w": round(item.heat_load_w, 1),
                    "allowed_w": round(allowed, 1),
                    "fans": item.fan_count,
                }
            )
    measured = {"max_heat_utilisation": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 台柜体散热不足", measured, {"offenders": offenders})
    return _ok("柜内发热量在散热能力内", measured)


def grounding(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """接地铜排截面不得小于相排的一半且不低于下限；每台至少两个接地孔。"""
    min_pe = float(rule.threshold["min_pe_mm2"])
    ratio = float(rule.threshold["pe_ratio"])
    min_holes = int(rule.threshold["min_ground_holes"])
    offenders = []
    for item in _items(ctx):
        required = max(min_pe, ratio * item.busbar.area_mm2)
        if item.pe_busbar_mm2 + TOL < required:
            offenders.append(
                {"item": item.id, "issue": "接地铜排截面不足", "pe_mm2": item.pe_busbar_mm2, "required_mm2": round(required, 2)}
            )
        ground_holes = [hole for hole in item.holes if hole.kind == "ground"]
        if len(ground_holes) < min_holes:
            offenders.append({"item": item.id, "issue": "接地孔不足", "holes": len(ground_holes), "required": min_holes})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处接地不合格", measured, {"offenders": offenders})
    return _ok("接地铜排截面与接地孔数量合格", measured)


def busbar_support(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """母线支撑数量必须覆盖最大支撑间距。"""
    max_spacing = float(rule.threshold["max_spacing_mm"])
    min_count = int(rule.threshold["min_count"])
    offenders = []
    worst = None
    for item in _items(ctx):
        required = required_supports(item.busbar.length, max_spacing, min_count)
        worst = required if worst is None else max(worst, required)
        if item.support_count < required:
            offenders.append(
                {"item": item.id, "issue": "母线支撑不足", "supports": item.support_count, "required": required}
            )
    measured = {"max_required_supports": worst}
    if offenders:
        return _bad(f"{len(offenders)} 处母线支撑不足", measured, {"offenders": offenders})
    return _ok("母线支撑数量满足最大支撑间距", measured)


def surface_treatment(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """表面处理必须与牌号兼容：冷轧板喷塑或镀锌，敷铝锌板镀锌，不锈钢不涂装。"""
    table: Mapping[str, Sequence[str]] = rule.threshold["compatible"]
    offenders = []
    for item in _items(ctx):
        allowed = [str(value) for value in table.get(item.material.kind, [])]
        if item.finish not in allowed:
            offenders.append(
                {"item": item.id, "issue": "表面处理与牌号不兼容", "kind": item.material.kind, "finish": item.finish, "allowed": allowed}
            )
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处表面处理不兼容", measured, {"offenders": offenders})
    return _ok("表面处理与柜体牌号兼容", measured)


def bend_radius(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """折弯内半径必须在板厚的 1–3 倍之间，过小开裂、过大回弹难控。"""
    min_factor = float(rule.threshold["min_factor"])
    max_factor = float(rule.threshold["max_factor"])
    radius = float(ctx.design["process"]["bend_radius_mm"])
    offenders = []
    ratios = []
    for item in _items(ctx):
        ratio = radius / item.thickness if item.thickness else 0.0
        ratios.append(round(ratio, 2))
        if ratio + TOL < min_factor or ratio - TOL > max_factor:
            offenders.append(
                {"item": item.id, "issue": "折弯半径与板厚不匹配", "radius_mm": radius, "thickness_mm": item.thickness, "ratio": round(ratio, 2)}
            )
    measured = {"bend_radius_mm": radius, "ratios": sorted(set(ratios))}
    if offenders:
        return _bad(f"{len(offenders)} 处折弯半径不合格", measured, {"offenders": offenders})
    return _ok("折弯内半径在板厚的 1–3 倍之间", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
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
    "CABINET_PLATE_THICKNESS": plate_thickness,
    "CABINET_SIZE_LIMIT": cabinet_size,
    "IP_RATING": ip_rating,
    "BUSBAR_CURRENT": busbar_current,
    "ELECTRICAL_CLEARANCE": electrical_clearance,
    "COMPONENT_SPACING": component_spacing,
    "DOOR_CUTOUT": door_cutout,
    "THERMAL_LOAD": thermal_load,
    "GROUNDING": grounding,
    "BUSBAR_SUPPORT": busbar_support,
    "SURFACE_TREATMENT": surface_treatment,
    "BEND_RADIUS": bend_radius,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "LASER_KERF_RANGE": laser_kerf,
}
