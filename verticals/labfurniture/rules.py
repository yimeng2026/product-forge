"""实验室家具可加工性规则的评估器。"""

from __future__ import annotations

from typing import Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import Item, Part

TOL = 1e-6


def _ok(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured=None, details=None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _worktop_part(item: Item) -> Part | None:
    return item.part("worktop")


def worktop_medium(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面材料必须耐得住使用介质：酸碱选环氧/PP/陶瓷，溶剂选理化板/陶瓷/316。"""
    table: Mapping[str, Sequence[str]] = rule.threshold["mediums"]
    offenders = []
    checked = 0
    for item in _items(ctx):
        if item.worktop is None:
            continue
        checked += 1
        allowed = [str(value) for value in table.get(item.medium, [])]
        if item.worktop.kind not in allowed:
            offenders.append(
                {"item": item.id, "issue": "台面材料不耐该介质", "medium": item.medium, "kind": item.worktop.kind, "allowed": allowed}
            )
    measured = {"checked": checked}
    if offenders:
        return _bad(f"{len(offenders)} 处台面材料与介质不匹配", measured, {"offenders": offenders})
    return _ok("台面材料与使用介质匹配", measured)


def worktop_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面承重：按单位厚度承载力或固定承载力校核设计载荷。"""
    factors: Mapping[str, float] = rule.threshold["factors"]
    fixed: Mapping[str, float] = rule.threshold["fixed_capacity_kg_m2"]
    offenders = []
    worst = None
    checked = 0
    for item in _items(ctx):
        if item.worktop is None:
            continue
        checked += 1
        kind = item.worktop.kind
        capacity = float(fixed.get(kind, 0.0)) or float(factors.get(kind, 0.0)) * item.worktop.thickness
        utilisation = item.load_kg_m2 / capacity if capacity else 0.0
        worst = utilisation if worst is None else max(worst, utilisation)
        if item.load_kg_m2 - TOL > capacity:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "台面载荷超过承载能力",
                    "load_kg_m2": item.load_kg_m2,
                    "capacity_kg_m2": round(capacity, 1),
                }
            )
    measured = {"checked": checked, "max_load_utilisation": round(worst, 3) if worst is not None else None}
    if offenders:
        return _bad(f"{len(offenders)} 种台面承重不足", measured, {"offenders": offenders})
    return _ok("台面承重满足设计载荷", measured)


def worktop_thickness_edge(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面厚度必须是常备规格，台面悬挑控制在 10–30 mm。"""
    table: Mapping[str, Sequence[float]] = rule.threshold["thickness"]
    min_edge = float(rule.threshold["min_edge_mm"])
    max_edge = float(rule.threshold["max_edge_mm"])
    offenders = []
    checked = 0
    for item in _items(ctx):
        if item.worktop is None:
            continue
        checked += 1
        allowed = [float(value) for value in table.get(item.worktop.kind, [])]
        if not any(abs(item.worktop.thickness - value) <= TOL for value in allowed):
            offenders.append(
                {"item": item.id, "issue": "台面厚度不是常备规格", "thickness_mm": item.worktop.thickness, "allowed_mm": allowed}
            )
        if item.edge_overhang + TOL < min_edge or item.edge_overhang - TOL > max_edge:
            offenders.append(
                {"item": item.id, "issue": "台面悬挑超出范围", "edge_overhang_mm": item.edge_overhang, "range_mm": [min_edge, max_edge]}
            )
    measured = {"checked": checked}
    if offenders:
        return _bad(f"{len(offenders)} 处台面厚度或悬挑不合格", measured, {"offenders": offenders})
    return _ok("台面厚度与边缘悬挑合格", measured)


def body_medium(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """柜体防酸碱：酸碱环境必须用 PP 板柜体，普通环境可用 18 mm 防潮板。"""
    table: Mapping[str, Sequence[str]] = rule.threshold["mediums"]
    offenders = []
    for item in _items(ctx):
        allowed = [str(value) for value in table.get(item.medium, [])]
        if item.body is None:
            offenders.append({"item": item.id, "issue": "缺少柜体材料"})
            continue
        if item.body.kind not in allowed:
            offenders.append(
                {"item": item.id, "issue": "柜体材料不耐该介质", "medium": item.medium, "kind": item.body.kind, "allowed": allowed}
            )
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处柜体材料与介质不匹配", measured, {"offenders": offenders})
    return _ok("柜体材料与使用介质匹配", measured)


def utility_holes(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """台面水电孔：到台面边净距、孔间距、孔径与数量上限。"""
    min_margin = float(rule.threshold["min_margin_mm"])
    min_spacing = float(rule.threshold["min_spacing_mm"])
    min_diameter = float(rule.threshold["min_diameter_mm"])
    max_diameter = float(rule.threshold["max_diameter_mm"])
    max_count = int(rule.threshold["max_count"])
    offenders = []
    worst_margin = None
    worst_spacing = None
    for item in _items(ctx):
        worktop = _worktop_part(item)
        if worktop is None:
            continue
        if len(item.utilities) > max_count:
            offenders.append({"item": item.id, "issue": "水电孔数量过多", "count": len(item.utilities), "limit": max_count})
        for utility in item.utilities:
            margin = min(
                utility.x - utility.diameter / 2,
                utility.y - utility.diameter / 2,
                worktop.length - (utility.x + utility.diameter / 2),
                worktop.width - (utility.y + utility.diameter / 2),
            )
            worst_margin = margin if worst_margin is None else min(worst_margin, margin)
            if margin + TOL < min_margin:
                offenders.append({"item": item.id, "issue": "水电孔离台面边过近", "margin_mm": round(margin, 2)})
            if utility.diameter + TOL < min_diameter or utility.diameter - TOL > max_diameter:
                offenders.append({"item": item.id, "issue": "水电孔径超出范围", "diameter_mm": utility.diameter})
        for index, first in enumerate(item.utilities):
            for second in item.utilities[index + 1 :]:
                spacing = ((first.x - second.x) ** 2 + (first.y - second.y) ** 2) ** 0.5
                worst_spacing = spacing if worst_spacing is None else min(worst_spacing, spacing)
                if spacing + TOL < min_spacing:
                    offenders.append({"item": item.id, "issue": "水电孔间距过小", "spacing_mm": round(spacing, 2)})
    measured = {
        "min_margin_mm": round(worst_margin, 2) if worst_margin is not None else None,
        "min_spacing_mm": round(worst_spacing, 2) if worst_spacing is not None else None,
    }
    if offenders:
        return _bad(f"{len(offenders)} 处水电孔不合格", measured, {"offenders": offenders})
    return _ok("水电孔边距、间距与孔径合格", measured)


def face_velocity(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """通风柜面风速 = 排风量 ÷ 开口面积，必须落在 0.4–0.6 m/s。"""
    low = float(rule.threshold["min_m_s"])
    high = float(rule.threshold["max_m_s"])
    offenders = []
    measured = {}
    for item in _items(ctx):
        if item.airflow is None:
            continue
        velocity = item.airflow.face_velocity
        measured[item.id] = round(velocity, 3)
        if velocity + TOL < low or velocity - TOL > high:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "面风速超出范围",
                    "face_velocity_m_s": round(velocity, 3),
                    "range_m_s": [low, high],
                    "airflow_m3h": item.airflow.airflow_m3h,
                    "opening_area_m2": round(item.airflow.opening_area_m2, 4),
                }
            )
    if offenders:
        return _bad(f"{len(offenders)} 台设备面风速不合格", measured, {"offenders": offenders})
    return _ok("通风柜面风速在 0.4–0.6 m/s", measured)


def duct_velocity(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """管道风速 = 排风量 ÷ 管道截面积，必须落在 8–12 m/s。"""
    low = float(rule.threshold["min_m_s"])
    high = float(rule.threshold["max_m_s"])
    offenders = []
    measured = {}
    for item in _items(ctx):
        if item.airflow is None:
            continue
        velocity = item.airflow.duct_velocity
        measured[item.id] = round(velocity, 3)
        if velocity + TOL < low or velocity - TOL > high:
            offenders.append(
                {
                    "item": item.id,
                    "issue": "管道风速超出范围",
                    "duct_velocity_m_s": round(velocity, 3),
                    "range_m_s": [low, high],
                    "duct_diameter_mm": item.airflow.duct_diameter,
                }
            )
    if offenders:
        return _bad(f"{len(offenders)} 台设备管道风速不合格", measured, {"offenders": offenders})
    return _ok("管道风速在 8–12 m/s", measured)


def sink_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """洗涤台必须有水槽，水槽到台面边净距与水槽面积占比受限。"""
    min_margin = float(rule.threshold["min_margin_mm"])
    max_ratio = float(rule.threshold["max_area_ratio"])
    offenders = []
    worst = 0.0
    for item in _items(ctx):
        if item.category == "sink_table":
            if item.sink is None:
                offenders.append({"item": item.id, "issue": "洗涤台缺少水槽"})
                continue
        elif item.sink is not None:
            offenders.append({"item": item.id, "issue": "该品类不允许水槽"})
            continue
        worktop = _worktop_part(item)
        if worktop is None or item.sink is None:
            continue
        margin = min((worktop.length - item.sink.width) / 2.0, (worktop.width - item.sink.height) / 2.0)
        ratio = item.sink.area_m2 / worktop.area_m2 if worktop.area_m2 else 1.0
        worst = max(worst, ratio)
        if margin + TOL < min_margin:
            offenders.append({"item": item.id, "issue": "水槽离台面边过近", "margin_mm": round(margin, 2)})
        if ratio - TOL > max_ratio:
            offenders.append({"item": item.id, "issue": "水槽面积占比过大", "ratio": round(ratio, 3)})
    measured = {"max_sink_ratio": round(worst, 4)}
    if offenders:
        return _bad(f"{len(offenders)} 处水槽不合格", measured, {"offenders": offenders})
    return _ok("水槽边距与面积占比合格", measured)


def shelf_load(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """试剂架层数与每层承重上限。"""
    max_per_layer = float(rule.threshold["max_per_layer_kg"])
    min_layers = int(rule.threshold["min_layers"])
    max_layers = int(rule.threshold["max_layers"])
    offenders = []
    for item in _items(ctx):
        if item.category != "reagent_shelf":
            continue
        if item.shelf_layers < min_layers or item.shelf_layers > max_layers:
            offenders.append({"item": item.id, "issue": "层板数量超出范围", "layers": item.shelf_layers, "range": [min_layers, max_layers]})
        if item.shelf_load_kg > max_per_layer + TOL:
            offenders.append({"item": item.id, "issue": "每层载荷过大", "load_kg": item.shelf_load_kg, "limit_kg": max_per_layer})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处试剂架层板不合格", measured, {"offenders": offenders})
    return _ok("试剂架层数与层载合格", measured)


def balance_table_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """天平台必须用厚环氧/陶瓷台面，带调平脚与减振垫。"""
    materials = [str(value) for value in rule.threshold["materials"]]
    min_thickness = float(rule.threshold["min_thickness_mm"])
    min_feet = int(rule.threshold["min_feet"])
    offenders = []
    for item in _items(ctx):
        if item.category != "balance_table":
            continue
        if item.worktop is None or item.worktop.kind not in materials:
            offenders.append({"item": item.id, "issue": "天平台台面材料不合规", "kind": item.worktop_kind})
        if item.worktop_thickness + TOL < min_thickness:
            offenders.append({"item": item.id, "issue": "天平台台面过薄", "thickness_mm": item.worktop_thickness})
        if item.leveling_feet < min_feet:
            offenders.append({"item": item.id, "issue": "调平脚不足", "feet": item.leveling_feet, "required": min_feet})
        if not item.vibration_pad:
            offenders.append({"item": item.id, "issue": "缺少减振垫"})
    measured = {"checked": sum(1 for item in _items(ctx) if item.category == "balance_table")}
    if offenders:
        return _bad(f"{len(offenders)} 处天平台不合格", measured, {"offenders": offenders})
    return _ok("天平台台面、调平脚与减振垫合格", measured)


def overall_size(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """整体尺寸限值与单块部件是否放得进标准板材。"""
    table: Mapping[str, Mapping[str, float]] = rule.threshold
    offenders = []
    worst = None
    for item in _items(ctx):
        limits = table.get(item.category, {})
        for dim, value in (("width", item.width), ("height", item.height), ("depth", item.depth)):
            limit = float(limits.get(f"max_{dim}_mm", 0.0))
            if limit and value > limit + TOL:
                offenders.append({"item": item.id, "dimension": dim, "value_mm": value, "limit_mm": limit})
        for part in item.parts:
            material = item.worktop if (item.worktop is not None and part.material_id == item.worktop.id) else item.body
            assert material is not None
            fits_a = part.length <= material.sheet_length + TOL and part.width <= material.sheet_width + TOL
            fits_b = part.length <= material.sheet_width + TOL and part.width <= material.sheet_length + TOL
            if not (fits_a or fits_b):
                offenders.append({"item": item.id, "part": part.key, "issue": "部件放不进板材", "size_mm": [part.length, part.width]})
            worst = max(worst or 0.0, part.length)
    measured = {"checked": len(_items(ctx)), "max_part_mm": round(worst, 1) if worst else None}
    if offenders:
        return _bad(f"{len(offenders)} 处整体尺寸超限", measured, {"offenders": offenders})
    return _ok("整体尺寸与部件均放得进标准板材", measured)


def edge_band_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """封边条厚度工艺窗口。"""
    low = float(rule.threshold["min_mm"])
    high = float(rule.threshold["max_mm"])
    offenders = []
    for item in _items(ctx):
        if item.edge_band + TOL < low or item.edge_band - TOL > high:
            offenders.append({"item": item.id, "issue": "封边条厚度超出范围", "edge_band_mm": item.edge_band})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处封边规格不合格", measured, {"offenders": offenders})
    return _ok("封边条厚度在工艺窗口内", measured)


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
    "WORKTOP_MEDIUM": worktop_medium,
    "WORKTOP_LOAD": worktop_load,
    "WORKTOP_THICKNESS_EDGE": worktop_thickness_edge,
    "BODY_MEDIUM": body_medium,
    "UTILITY_HOLES": utility_holes,
    "FACE_VELOCITY": face_velocity,
    "DUCT_VELOCITY": duct_velocity,
    "SINK_SPEC": sink_spec,
    "SHELF_LOAD": shelf_load,
    "BALANCE_TABLE_SPEC": balance_table_spec,
    "OVERALL_SIZE": overall_size,
    "EDGE_BAND_SPEC": edge_band_spec,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "SAW_KERF_RANGE": saw_kerf,
}
