"""地板/木饰面可加工性规则的评估器。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.evidence import FAIL, PASS
from core.rules import Rule, RuleContext, RuleOutcome

from .model import Item

TOL = 1e-6


def _ok(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(PASS, message, measured, details)


def _bad(message: str, measured: Any = None, details: Any = None) -> RuleOutcome:
    return RuleOutcome(FAIL, message, measured, details)


def _items(ctx: RuleContext) -> Sequence[Item]:
    (items,) = ctx.require("items")
    return items


def _out_of_band(value: float, band: Sequence[float]) -> bool:
    low, high = float(band[0]), float(band[1])
    return value + TOL < low or value - TOL > high


def floor_thickness(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """板厚必须落在该品类的限窗内：实木 15/18、强化与 SPC 8/12、踏步固定 18 等。"""
    table: Mapping[str, Any] = rule.threshold["categories"]
    offenders: list[dict[str, Any]] = []
    seen: dict[str, list[float]] = {}
    for item in _items(ctx):
        allowed = [float(value) for value in table.get(item.category, [])]
        seen.setdefault(item.category, []).append(item.thickness)
        if not allowed:
            offenders.append({"item": item.id, "issue": "品类未定义板厚窗口", "category": item.category})
        elif not any(abs(item.thickness - value) <= TOL for value in allowed):
            offenders.append(
                {"item": item.id, "category": item.category, "thickness_mm": item.thickness, "allowed_mm": allowed}
            )
    measured = {key: sorted(set(values)) for key, values in seen.items()}
    if offenders:
        return _bad(f"{len(offenders)} 处板厚与品类不匹配", measured, {"offenders": offenders})
    return _ok("板厚落在各品类的限窗内", measured)


def tongue_groove(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """企口/锁扣尺寸与板厚的比例：太薄易崩边，太深会削掉芯层。"""
    cfg: Mapping[str, Any] = rule.threshold
    tongue: Mapping[str, Any] = cfg["tongue"]
    click: Mapping[str, Any] = cfg["click"]
    offenders: list[dict[str, Any]] = []
    ratios: list[float] = []
    for item in _items(ctx):
        thickness = item.thickness
        if thickness <= 0:
            offenders.append({"item": item.id, "issue": "板厚不为正"})
            continue
        if item.joint == "tongue":
            checks = (
                ("tongue_thickness_mm", item.tongue_thickness / thickness, tongue["thickness_ratio"]),
                ("tongue_width_mm", item.tongue_width / thickness, tongue["width_ratio"]),
                ("groove_depth_mm", item.groove_depth / thickness, tongue["groove_depth_ratio"]),
            )
            for name, ratio, band in checks:
                ratios.append(round(ratio, 4))
                if _out_of_band(ratio, band):
                    offenders.append(
                        {"item": item.id, "field": name, "ratio": round(ratio, 3), "band": [float(v) for v in band]}
                    )
            if item.groove_depth + TOL < item.tongue_width + 0.5:
                offenders.append(
                    {
                        "item": item.id,
                        "issue": "槽深不足以容纳榫舌",
                        "groove_depth_mm": item.groove_depth,
                        "tongue_width_mm": item.tongue_width,
                    }
                )
        elif item.joint == "click":
            ratio = item.click_depth / thickness
            ratios.append(round(ratio, 4))
            if _out_of_band(ratio, click["depth_ratio"]):
                offenders.append(
                    {"item": item.id, "field": "click_depth_mm", "ratio": round(ratio, 3), "band": [float(v) for v in click["depth_ratio"]]}
                )
            low, high = (float(click["angle_deg"][0]), float(click["angle_deg"][1]))
            if item.click_angle + TOL < low or item.click_angle - TOL > high:
                offenders.append(
                    {"item": item.id, "field": "click_angle_deg", "value": item.click_angle, "band": [low, high]}
                )
    measured = {"ratios": sorted(set(ratios))} if ratios else {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处企口/锁扣尺寸与板厚不匹配", measured, {"offenders": offenders})
    return _ok("企口/锁扣尺寸与板厚比例合格", measured)


def moisture_content(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """含水率按基材分档：实木 6–12%、多层 6–10%、强化/SPC 4–8%。"""
    bands: Mapping[str, Any] = rule.threshold["bands"]
    offenders: list[dict[str, Any]] = []
    seen: dict[str, list[float]] = {}
    for item in _items(ctx):
        band = bands.get(item.material.kind)
        seen.setdefault(item.material.kind, []).append(item.material.moisture_pct)
        if band is None:
            offenders.append({"item": item.id, "issue": "基材未定义含水率区间", "kind": item.material.kind})
            continue
        if _out_of_band(item.material.moisture_pct, band):
            offenders.append(
                {
                    "item": item.id,
                    "kind": item.material.kind,
                    "moisture_pct": item.material.moisture_pct,
                    "band_pct": [float(v) for v in band],
                }
            )
    measured = {key: [min(values), max(values)] for key, values in seen.items()}
    if offenders:
        return _bad(f"{len(offenders)} 处含水率超出区间", measured, {"offenders": offenders})
    return _ok("含水率落在基材对应的区间内", measured)


def wear_layer(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """耐磨等级与耐磨层厚度对应：AC3/AC4/AC5 → 0.3/0.45/0.6 mm，SPC 为 0.3/0.5 mm。"""
    cfg: Mapping[str, Any] = rule.threshold
    surfaces = [str(value) for value in cfg["surfaces"]]
    wearing: Mapping[str, Any] = cfg["wearing"]
    tolerance = float(cfg["tolerance_mm"])
    offenders: list[dict[str, Any]] = []
    measured_rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.material.surface not in surfaces:
            continue
        table = wearing.get(item.material.kind, wearing["default"])
        expected = table.get(item.material.wear_class)
        measured_rows.append(
            {
                "item": item.id,
                "kind": item.material.kind,
                "wear_class": item.material.wear_class,
                "wear_layer_mm": item.material.wear_layer_mm,
                "expected_mm": expected,
            }
        )
        if expected is None:
            offenders.append(
                {"item": item.id, "issue": "该基材不支持此耐磨等级", "wear_class": item.material.wear_class}
            )
        elif abs(item.material.wear_layer_mm - float(expected)) > tolerance + TOL:
            offenders.append(
                {
                    "item": item.id,
                    "wear_class": item.material.wear_class,
                    "wear_layer_mm": item.material.wear_layer_mm,
                    "expected_mm": float(expected),
                }
            )
    measured = {"rows": measured_rows}
    if offenders:
        return _bad(f"{len(offenders)} 处耐磨层与耐磨等级不匹配", measured, {"offenders": offenders})
    return _ok("耐磨层厚度与耐磨等级匹配", measured)


def dimension_tolerance(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """长/宽/厚公差与翘曲：地板是干法铺装，公差过大会出现高低差与缝隙。"""
    cfg: Mapping[str, Any] = rule.threshold
    limits = (
        ("length_tolerance", "length_mm"),
        ("width_tolerance", "width_mm"),
        ("thickness_tolerance", "thickness_mm"),
        ("warpage", "warpage_mm"),
    )
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        for field, key in limits:
            value = float(getattr(item, field))
            limit = float(cfg[key])
            if value - TOL > limit:
                offenders.append({"item": item.id, "field": "{}_mm".format(field), "value_mm": value, "limit_mm": limit})
    measured = {"checked": len(_items(ctx))}
    if offenders:
        return _bad(f"{len(offenders)} 处公差或翘曲超限", measured, {"offenders": offenders})
    return _ok("长宽厚公差与翘曲在允许范围内", measured)


def installation_waste(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """铺装损耗按拼花方式取区间：直铺 3–8%、人字拼 8–12%、鱼骨拼 10–15%。"""
    patterns: Mapping[str, Any] = rule.threshold["patterns"]
    offenders: list[dict[str, Any]] = []
    seen: dict[str, list[float]] = {}
    for item in _items(ctx):
        band = patterns.get(item.pattern)
        seen.setdefault(item.pattern, []).append(item.waste_rate)
        if band is None:
            offenders.append({"item": item.id, "issue": "拼花方式未定义损耗区间", "pattern": item.pattern})
            continue
        if _out_of_band(item.waste_rate, band):
            offenders.append(
                {
                    "item": item.id,
                    "pattern": item.pattern,
                    "waste_rate": item.waste_rate,
                    "band": [float(v) for v in band],
                }
            )
    measured = {key: [min(values), max(values)] for key, values in seen.items()}
    if offenders:
        return _bad(f"{len(offenders)} 处损耗率超出拼花方式区间", measured, {"offenders": offenders})
    return _ok("铺装损耗率落在拼花方式对应的区间内", measured)


def pattern_alignment(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """人字拼/鱼骨拼的板长宽比与切角：比例失衡会让图案跑偏。"""
    cfg: Mapping[str, Any] = rule.threshold
    patterns = [str(value) for value in cfg["patterns"]]
    ratio_band = cfg["ratio"]
    angles_by_pattern: Mapping[str, Any] = cfg["angles_by_pattern"]
    fallback = [float(value) for value in cfg["angles_deg"]]
    offenders: list[dict[str, Any]] = []
    measured_rows: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.pattern not in patterns:
            continue
        ratio = item.pattern_ratio
        measured_rows.append(
            {
                "item": item.id,
                "pattern": item.pattern,
                "ratio": round(ratio, 3),
                "angle_deg": item.pattern_angle,
            }
        )
        if _out_of_band(ratio, ratio_band):
            offenders.append(
                {"item": item.id, "issue": "板长宽比超出范围", "ratio": round(ratio, 3), "band": [float(v) for v in ratio_band]}
            )
        allowed = [float(value) for value in angles_by_pattern.get(item.pattern, fallback)]
        if not any(abs(item.pattern_angle - value) <= TOL for value in allowed):
            offenders.append(
                {"item": item.id, "issue": "拼花切角不合格", "angle_deg": item.pattern_angle, "allowed_deg": allowed}
            )
    measured = {"rows": measured_rows}
    if offenders:
        return _bad(f"{len(offenders)} 处拼花比例或切角不合格", measured, {"offenders": offenders})
    return _ok("拼花板长宽比与切角合格", measured)


def stair_nosing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """踏步：踏面深 240–320、鼻线 ≥ 20、防滑槽 ≥ 2 且间距合理。"""
    cfg: Mapping[str, Any] = rule.threshold
    category = str(cfg["category"])
    depth_band = cfg["tread_depth_mm"]
    min_nosing = float(cfg["min_nosing_mm"])
    min_grooves = int(cfg["min_grooves"])
    spacing_band = cfg["groove_spacing_mm"]
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category != category:
            continue
        if _out_of_band(item.tread_depth, depth_band):
            offenders.append(
                {
                    "item": item.id,
                    "issue": "踏面深度不合格",
                    "tread_depth_mm": item.tread_depth,
                    "band": [float(v) for v in depth_band],
                }
            )
        if item.nosing + TOL < min_nosing:
            offenders.append({"item": item.id, "issue": "鼻线不足", "nosing_mm": item.nosing, "min_mm": min_nosing})
        if item.anti_slip_grooves < min_grooves:
            offenders.append(
                {"item": item.id, "issue": "防滑槽数量不足", "grooves": item.anti_slip_grooves, "min": min_grooves}
            )
        if item.anti_slip_grooves >= 1 and _out_of_band(item.groove_spacing, spacing_band):
            offenders.append(
                {
                    "item": item.id,
                    "issue": "防滑槽间距不合格",
                    "groove_spacing_mm": item.groove_spacing,
                    "band": [float(v) for v in spacing_band],
                }
            )
    measured = {"checked": sum(1 for item in _items(ctx) if item.category == category)}
    if offenders:
        return _bad(f"{len(offenders)} 处楼梯踏步尺寸不合格", measured, {"offenders": offenders})
    return _ok("踏面深度、鼻线、防滑槽与间距合格", measured)


def skirting_height(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """踢脚线高度 60–150 mm：过矮压不住伸缩缝，过高比例失调。"""
    cfg: Mapping[str, Any] = rule.threshold
    category = str(cfg["category"])
    band = cfg["height_mm"]
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category != category:
            continue
        if _out_of_band(item.plank_width, band):
            offenders.append(
                {"item": item.id, "height_mm": item.plank_width, "band": [float(v) for v in band]}
            )
    measured = {"checked": sum(1 for item in _items(ctx) if item.category == category)}
    if offenders:
        return _bad(f"{len(offenders)} 处踢脚线高度不合格", measured, {"offenders": offenders})
    return _ok("踢脚线高度在 60–150 mm 内", measured)


def edge_trim_width(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """收边条宽度不超过 60 mm，过宽遮不住墙脚还容易起拱。"""
    cfg: Mapping[str, Any] = rule.threshold
    category = str(cfg["category"])
    max_width = float(cfg["max_width_mm"])
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        if item.category != category:
            continue
        if item.plank_width - TOL > max_width:
            offenders.append({"item": item.id, "width_mm": item.plank_width, "limit_mm": max_width})
    measured = {"checked": sum(1 for item in _items(ctx) if item.category == category)}
    if offenders:
        return _bad(f"{len(offenders)} 处收边条宽度超限", measured, {"offenders": offenders})
    return _ok("收边条宽度不超过 60 mm", measured)


def sheet_fit(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """每块部件都要放得进 2440×1220 或 1200×600 的板材（允许旋转 90°）。"""
    sheets = [(float(row[0]), float(row[1])) for row in rule.threshold["sheets"]]
    offenders: list[dict[str, Any]] = []
    for item in _items(ctx):
        for part in item.parts:
            fits = any(
                (part.length <= length + TOL and part.width <= width + TOL)
                or (part.length <= width + TOL and part.width <= length + TOL)
                for length, width in sheets
            )
            if not fits:
                offenders.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "部件放不进标准板材",
                        "size_mm": [part.length, part.width],
                    }
                )
    measured = {"sheets_mm": [list(row) for row in sheets]}
    if offenders:
        return _bad(f"{len(offenders)} 块部件放不进标准板材", measured, {"offenders": offenders})
    return _ok("全部部件都能排进 2440×1220 或 1200×600 板材", measured)


def edge_band_spec(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    """封边条厚度 0.4–3.0 mm。"""
    band = rule.threshold["thickness_mm"]
    thickness = float(ctx.design["process"]["edge_band_thickness_mm"])
    measured = {"edge_band_thickness_mm": thickness, "band_mm": [float(v) for v in band]}
    if _out_of_band(thickness, band):
        return _bad(f"封边条厚度 {thickness:g} mm 超出 [{float(band[0]):g}, {float(band[1]):g}] 范围", measured)
    return _ok("封边条厚度在 0.4–3.0 mm 内", measured)


def sheet_spacing(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    spacing = float(ctx.design["process"]["sheet_spacing_mm"])
    measured = {"spacing_mm": spacing, "range_mm": [low, high]}
    if _out_of_band(spacing, (low, high)):
        return _bad(f"排版间距 {spacing:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("排版间距在工艺窗口内", measured)


def saw_kerf(rule: Rule, ctx: RuleContext) -> RuleOutcome:
    low = float(rule.threshold["min"])
    high = float(rule.threshold["max"])
    kerf = float(ctx.design["process"]["saw_kerf_mm"])
    measured = {"saw_kerf_mm": kerf, "range_mm": [low, high]}
    if _out_of_band(kerf, (low, high)):
        return _bad(f"锯缝 {kerf:g} mm 超出 [{low:g}, {high:g}] 范围", measured)
    return _ok("锯缝在设备范围内", measured)


RULE_EVALUATORS = {
    "FLOOR_THICKNESS": floor_thickness,
    "TONGUE_GROOVE": tongue_groove,
    "MOISTURE_CONTENT": moisture_content,
    "WEAR_LAYER": wear_layer,
    "DIMENSION_TOLERANCE": dimension_tolerance,
    "INSTALLATION_WASTE": installation_waste,
    "PATTERN_ALIGNMENT": pattern_alignment,
    "STAIR_NOSING": stair_nosing,
    "SKIRTING_HEIGHT": skirting_height,
    "EDGE_TRIM_WIDTH": edge_trim_width,
    "SHEET_FIT": sheet_fit,
    "EDGE_BAND_SPEC": edge_band_spec,
    "SHEET_SPACING_RANGE": sheet_spacing,
    "SAW_KERF_RANGE": saw_kerf,
}
