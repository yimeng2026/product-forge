"""家具垂直的规则评估器。

规则包决定查什么、阈值多少、多严重；这里决定怎么查。每个评估器只返回
PASS / FAIL / NOT_VERIFIED，缺数据时让 ctx.require 抛出，由引擎记为 NOT_VERIFIED。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.evidence import FAIL, NOT_VERIFIED, PASS
from core.geometry import sheet_area_breakdown
from core.rules import Evaluator, Rule, RuleContext, RuleOutcome

from .model import Panel
from .process import DOOR_GAP

ALL_EDGES = ("L1", "L2", "W1", "W2")


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _unknown(message: str, measured: Any = None) -> RuleOutcome:
    return RuleOutcome(NOT_VERIFIED, message, measured)


def _panels(ctx: RuleContext) -> Sequence[Panel]:
    (panels,) = ctx.require("panels")
    return panels


def _by_role(panels: Sequence[Panel], role: str) -> list[Panel]:
    return [panel for panel in panels if panel.role == role]


def room_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """柜体（含踢脚与门）必须完全落在房间范围内。"""
    room = ctx.design["room"]
    limit = float(rule.threshold)
    worst = 0.0
    offenders = []
    for cabinet in ctx.design["cabinets"]:
        overrun = max(
            cabinet["x"] + cabinet["width"] - room["width"],
            cabinet["depth"] - room["depth"],
            cabinet["z"] + cabinet["height"] - room["height"],
        )
        worst = max(worst, overrun)
        if overrun > limit:
            offenders.append({"cabinet": cabinet["id"], "overrun_mm": round(overrun, 3)})
    measured = {"max_overrun_mm": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 个柜体超出房间", measured, {"offenders": offenders})
    return _ok("所有柜体均在房间范围内", measured)


def panel_max_length(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """板件长边（length 与 width 中较大者）不得超过大板长度。"""
    panels = _panels(ctx)
    limit = float(rule.threshold)
    offenders = [{"panel": panel.id, "long_side_mm": max(panel.length, panel.width)} for panel in panels if max(panel.length, panel.width) > limit]
    measured = {"max_long_side_mm": max(max(panel.length, panel.width) for panel in panels)}
    if offenders:
        return _bad(f"{len(offenders)} 种板件长边超过 {limit:g} mm", measured, {"offenders": offenders})
    return _ok(f"板件长边最大 {measured['max_long_side_mm']:g} mm，不超过 {limit:g} mm", measured)


def panel_max_width(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """板件短边（length 与 width 中较小者）不得超过大板宽度。"""
    panels = _panels(ctx)
    limit = float(rule.threshold)
    offenders = [{"panel": panel.id, "short_side_mm": min(panel.length, panel.width)} for panel in panels if min(panel.length, panel.width) > limit]
    measured = {"max_short_side_mm": max(min(panel.length, panel.width) for panel in panels)}
    if offenders:
        return _bad(f"{len(offenders)} 种板件短边超过 {limit:g} mm", measured, {"offenders": offenders})
    return _ok(f"板件短边最大 {measured['max_short_side_mm']:g} mm，不超过 {limit:g} mm", measured)


def panel_min_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    panels = _panels(ctx)
    limit = float(rule.threshold)
    offenders = [
        {"panel": panel.id, "min_side_mm": min(panel.length, panel.width)}
        for panel in panels
        if min(panel.length, panel.width) < limit
    ]
    measured = {"min_side_mm": min(min(panel.length, panel.width) for panel in panels)}
    if offenders:
        return _bad(f"{len(offenders)} 种板件短边小于 {limit:g} mm", measured, {"offenders": offenders})
    return _ok(f"最小板件短边 {measured['min_side_mm']:g} mm，不小于 {limit:g} mm", measured)


def saw_kerf_min(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    kerf = float(ctx.design["process"]["kerf"])
    limit = float(rule.threshold)
    measured = {"kerf_mm": kerf}
    if kerf < limit:
        return _bad(f"锯缝 {kerf:g} mm 小于下限 {limit:g} mm", measured)
    return _ok(f"锯缝 {kerf:g} mm 不小于 {limit:g} mm", measured)


def trim_margin_min(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    trim = float(ctx.design["process"]["trim"])
    limit = float(rule.threshold)
    measured = {"trim_mm": trim}
    if trim < limit:
        return _bad(f"修边余量 {trim:g} mm 小于下限 {limit:g} mm", measured)
    return _ok(f"修边余量 {trim:g} mm 不小于 {limit:g} mm", measured)


def _finished_door_sizes(design: Mapping[str, Any]) -> list[dict[str, Any]]:
    """按设计推算每扇门的成品尺寸（未扣除封边）。"""
    sizes = []
    for cabinet in design["cabinets"]:
        doors = cabinet.get("doors", [])
        if not doors:
            continue
        width = (cabinet["width"] - (len(doors) + 1) * DOOR_GAP) / len(doors)
        for door in doors:
            sizes.append(
                {
                    "cabinet": cabinet["id"],
                    "door": door["id"],
                    "panel_id": f"{cabinet['id']}.door.{door['id']}",
                    "width_mm": round(width, 3),
                    "height_mm": round(cabinet["height"] - 2 * DOOR_GAP, 3),
                }
            )
    return sizes


def door_min_width(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    limit = float(rule.threshold)
    doors = _finished_door_sizes(ctx.design)
    if not doors:
        return _ok("不适用：设计中没有门", {"doors": 0})
    offenders = [door for door in doors if door["width_mm"] < limit]
    measured = {"doors": len(doors), "min_width_mm": min(door["width_mm"] for door in doors)}
    if offenders:
        return _bad(f"{len(offenders)} 扇门宽度小于 {limit:g} mm", measured, {"offenders": offenders})
    return _ok(f"最窄门宽 {measured['min_width_mm']:g} mm，不小于 {limit:g} mm", measured)


def door_max_weight(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    panels = _panels(ctx)
    limit = float(rule.threshold)
    densities = {item["id"]: item.get("density_kg_m3") for item in ctx.design["materials"]}
    doors = _by_role(panels, "door")
    if not doors:
        return _ok("不适用：没有门板", {"doors": 0})
    heaviest = 0.0
    offenders = []
    no_density = []
    for door in doors:
        density = densities.get(door.material_id)
        if density is None:
            no_density.append(door.id)
            continue
        weight = door.length * door.width * door.thickness * float(density) / 1e9
        heaviest = max(heaviest, weight)
        if weight > limit:
            offenders.append({"panel": door.id, "weight_kg": round(weight, 3)})
    if no_density:
        return _unknown(f"{len(no_density)} 扇门缺少板材密度，无法核算重量", {"panels": no_density})
    measured = {"doors": len(doors), "max_weight_kg": round(heaviest, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 扇门超过 {limit:g} kg", measured, {"offenders": offenders})
    return _ok(f"最重门板 {heaviest:.2f} kg，不超过 {limit:g} kg", measured)


def door_hinge_count(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """按门高查规则包里的铰链数量表，核对门板上的杯孔数。"""
    panels = {panel.id: panel for panel in _panels(ctx)}
    table = rule.threshold
    if not isinstance(table, Mapping):
        raise TypeError("DOOR_HINGE_COUNT 的阈值应为对象：{门高上限: 铰链数, default: ...}")
    steps = sorted((float(key), int(value)) for key, value in table.items() if key != "default")
    fallback = int(table.get("default", steps[-1][1] if steps else 2))

    def required(height: float) -> int:
        for limit, count in steps:
            if height <= limit:
                return count
        return fallback

    doors = _finished_door_sizes(ctx.design)
    if not doors:
        return _ok("不适用：设计中没有门", {"doors": 0})
    offenders = []
    counts = []
    for door in doors:
        panel = panels.get(door["panel_id"])
        if panel is None:
            return _unknown(f"找不到门板 {door['panel_id']}")
        count = sum(1 for hole in panel.holes if hole.purpose == "hinge_cup")
        counts.append(count)
        need = required(door["height_mm"])
        if count < need:
            offenders.append({"panel": panel.id, "height_mm": door["height_mm"], "hinges": count, "required": need})
    measured = {"doors": len(doors), "min_hinges": min(counts)}
    if offenders:
        return _bad(f"{len(offenders)} 扇门铰链数量不足", measured, {"offenders": offenders})
    return _ok(f"{len(doors)} 扇门的铰链数量均满足门高要求", measured)


def shelf_max_span(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    panels = _panels(ctx)
    limit = float(rule.threshold)
    shelves = _by_role(panels, "shelf")
    if not shelves:
        return _ok("不适用：没有层板", {"shelves": 0})
    offenders = [{"panel": shelf.id, "span_mm": shelf.length} for shelf in shelves if shelf.length > limit]
    measured = {"shelves": sum(shelf.qty for shelf in shelves), "max_span_mm": max(shelf.length for shelf in shelves)}
    if offenders:
        return _bad(f"{len(offenders)} 种层板跨度超过 {limit:g} mm", measured, {"offenders": offenders})
    return _ok(f"层板最大跨度 {measured['max_span_mm']:g} mm，不超过 {limit:g} mm", measured)


def hole_min_edge_distance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """孔边到板件边缘的最小距离。"""
    panels = _panels(ctx)
    limit = float(rule.threshold)
    worst: float | None = None
    offenders = []
    for panel in panels:
        for hole in panel.holes:
            distance = min(hole.u, panel.length - hole.u, hole.v, panel.width - hole.v) - hole.diameter / 2
            worst = distance if worst is None else min(worst, distance)
            if distance < limit - 1e-9:
                offenders.append({"hole": hole.id, "panel": panel.id, "edge_distance_mm": round(distance, 3)})
    if worst is None:
        return _ok("不适用：没有孔", {"holes": 0})
    measured = {"min_edge_distance_mm": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 个孔的边距小于 {limit:g} mm", measured, {"offenders": offenders[:30]})
    return _ok(f"孔边到板边最小 {worst:g} mm，不小于 {limit:g} mm", measured)


def hole_max_depth_ratio(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """盲孔深度与板厚之比。"""
    panels = _panels(ctx)
    limit = float(rule.threshold)
    worst = 0.0
    offenders = []
    for panel in panels:
        for hole in panel.holes:
            if hole.through:
                continue
            ratio = hole.depth / panel.thickness
            worst = max(worst, ratio)
            if ratio > limit + 1e-9:
                offenders.append({"hole": hole.id, "panel": panel.id, "ratio": round(ratio, 3)})
    measured = {"max_depth_ratio": round(worst, 3)}
    if offenders:
        return _bad(f"{len(offenders)} 个盲孔深度超过板厚的 {limit:.0%}", measured, {"offenders": offenders[:30]})
    return _ok(f"盲孔最深为板厚的 {worst:.0%}，不超过 {limit:.0%}", measured)


def edge_band_required(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """指定用途的板件必须封边：门与抽屉面板四边全封，柜体板与层板至少封前边。"""
    panels = _panels(ctx)
    roles = set(rule.threshold)
    offenders = []
    for panel in panels:
        if panel.role not in roles:
            continue
        needed = ALL_EDGES if panel.role in ("door", "drawer_front") else ("L1",)
        missing = [edge for edge in needed if edge not in panel.bands]
        if missing:
            offenders.append({"panel": panel.id, "missing_edges": list(missing)})
    checked = sum(1 for panel in panels if panel.role in roles)
    measured = {"panels_checked": checked, "offenders": len(offenders)}
    if offenders:
        return _bad(f"{len(offenders)} 种板件未按要求封边", measured, {"offenders": offenders})
    return _ok(f"{checked} 种板件均已按要求封边", measured)


def drawer_slide_length(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """抽屉盒深度不能超过滑轨长度（留出规则包要求的余量）。"""
    clearance = float(rule.threshold)
    hardware = {item["id"]: item for item in ctx.design["hardware"]}
    offenders = []
    drawers = 0
    for cabinet in ctx.design["cabinets"]:
        for drawer in cabinet.get("drawers", []):
            drawers += 1
            slide = hardware[drawer["slide"]]
            slide_length = slide.get("slide_length")
            if slide_length is None:
                return _unknown(f"滑轨 {slide['id']} 没有 slide_length，无法核对抽屉 {drawer['id']}")
            if drawer["box_depth"] > slide_length - clearance:
                offenders.append({"drawer": drawer["id"], "box_depth_mm": drawer["box_depth"], "slide_length_mm": slide_length})
    if not drawers:
        return _ok("不适用：没有抽屉", {"drawers": 0})
    measured = {"drawers": drawers, "offenders": len(offenders)}
    if offenders:
        return _bad(f"{len(offenders)} 个抽屉盒深超过滑轨长度", measured, {"offenders": offenders})
    return _ok(f"{drawers} 个抽屉盒深均不超过滑轨长度", measured)


def sheet_utilization_min(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每种板材的板件面积占大板总面积的比例。"""
    (nesting,) = ctx.require("nesting")
    limit = float(rule.threshold)
    per_material: dict[str, list[float]] = {}
    for layout in nesting.sheets:
        areas = sheet_area_breakdown(layout, nesting.kerf, nesting.trim)
        per_material.setdefault(layout.spec.material, []).append(float(areas.parts / areas.sheet))
    if not per_material:
        return _ok("不适用：没有排版", {"materials": 0})
    utilization = {material: round(sum(values) / len(values), 4) for material, values in per_material.items()}
    offenders = [{"material": material, "utilization": value} for material, value in utilization.items() if value < limit]
    measured = {"utilization": utilization, "min": min(utilization.values())}
    if offenders:
        return _bad(f"{len(offenders)} 种板材利用率低于 {limit:.0%}", measured, {"offenders": offenders})
    return _ok(f"板材利用率最低 {measured['min']:.1%}，不低于 {limit:.0%}", measured)


def side_panel_min_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    panels = _panels(ctx)
    limit = float(rule.threshold)
    sides = _by_role(panels, "side")
    thinnest = min(side.thickness for side in sides)
    measured = {"min_thickness_mm": thinnest}
    if thinnest < limit:
        return _bad(f"最薄侧板 {thinnest:g} mm，小于 {limit:g} mm", measured)
    return _ok(f"最薄侧板 {thinnest:g} mm，不小于 {limit:g} mm", measured)


RULE_EVALUATORS: dict[str, Evaluator] = {
    "ROOM_FIT": room_fit,
    "PANEL_MAX_LENGTH": panel_max_length,
    "PANEL_MAX_WIDTH": panel_max_width,
    "PANEL_MIN_SIZE": panel_min_size,
    "SAW_KERF_MIN": saw_kerf_min,
    "TRIM_MARGIN_MIN": trim_margin_min,
    "DOOR_MIN_WIDTH": door_min_width,
    "DOOR_MAX_WEIGHT": door_max_weight,
    "DOOR_HINGE_COUNT": door_hinge_count,
    "SHELF_MAX_SPAN": shelf_max_span,
    "HOLE_MIN_EDGE_DISTANCE": hole_min_edge_distance,
    "HOLE_MAX_DEPTH_RATIO": hole_max_depth_ratio,
    "EDGE_BAND_REQUIRED": edge_band_required,
    "DRAWER_SLIDE_LENGTH": drawer_slide_length,
    "SHEET_UTILIZATION_MIN": sheet_utilization_min,
    "SIDE_PANEL_MIN_THICKNESS": side_panel_min_thickness,
}
