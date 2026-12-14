"""家具垂直的不变量：与规则包无关、每次运行都必须成立的检查。"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, not_verified, passed
from core.geometry import NestResult

from .costing import material_usage, money
from .model import Material, Panel

_AREA_TOLERANCE = Decimal("0.000001")  # m²，即 1 mm²


def check_panels(panels: Sequence[Panel], design: Mapping[str, Any]) -> Check:
    """板件账目：尺寸为正、数量为正、板材与封边引用存在、孔在板件范围内。"""
    materials = {item["id"]: item for item in design["materials"]}
    bands = {item["id"] for item in design["edge_banding"]["bands"]}
    ids = [panel.id for panel in panels]
    problems: list[str] = [f"板件 id 重复：{pid}" for pid in sorted({pid for pid in ids if ids.count(pid) > 1})]
    for panel in panels:
        if panel.length <= 0 or panel.width <= 0 or panel.thickness <= 0 or panel.qty < 1:
            problems.append(f"{panel.id}：尺寸或数量不为正")
        material = materials.get(panel.material_id)
        if material is None:
            problems.append(f"{panel.id}：板材 {panel.material_id} 不存在")
        elif abs(float(material["thickness"]) - panel.thickness) > 1e-9:
            problems.append(f"{panel.id}：板厚 {panel.thickness:g} 与板材 {panel.material_id} 不一致")
        for edge, band_id in panel.bands.items():
            if band_id not in bands:
                problems.append(f"{panel.id}：封边 {band_id}（{edge}）不存在")
        for hole in panel.holes:
            radius = hole.diameter / 2
            if not (radius < hole.u < panel.length - radius and radius < hole.v < panel.width - radius):
                problems.append(f"{hole.id}：孔超出板件 {panel.id} 的范围")
            if not hole.through and hole.depth >= panel.thickness:
                problems.append(f"{hole.id}：盲孔深度 {hole.depth:g} 不小于板厚 {panel.thickness:g}")
    measured = {
        "panel_types": len(panels),
        "pieces": sum(panel.qty for panel in panels),
        "holes": sum(len(panel.holes) * panel.qty for panel in panels),
        "problems": len(problems),
    }
    if problems:
        return failed("INV_PANEL_ACCOUNTING", KIND_INVARIANT, f"板件账目有 {len(problems)} 处问题", measured=measured, details={"problems": problems[:30]})
    return passed("INV_PANEL_ACCOUNTING", KIND_INVARIANT, f"{len(panels)} 种板件（共 {measured['pieces']} 件、{measured['holes']} 孔）账目一致", measured=measured)


def check_nesting_complete(result: NestResult, panels: Sequence[Panel]) -> Check:
    """每件板件恰好排上一次，且排在对应板材上。"""
    expected = Counter((panel.id, instance) for panel in panels for instance in range(1, panel.qty + 1))
    placed = Counter((placement.part_id, placement.instance) for layout in result.sheets for placement in layout.placements)
    materials = {panel.id: panel.material_id for panel in panels}
    wrong_material = sorted(
        f"{placement.part_id}#{placement.instance}"
        for layout in result.sheets
        for placement in layout.placements
        if layout.spec.material != materials.get(placement.part_id)
    )
    missing = sorted(f"{pid}#{instance}" for pid, instance in (expected - placed).elements())
    extra = sorted(f"{pid}#{instance}" for pid, instance in (placed - expected).elements())
    measured = {
        "expected": sum(expected.values()),
        "placed": sum(placed.values()),
        "unplaced": len(result.unplaced),
        "missing": len(missing),
        "unexpected": len(extra),
        "wrong_material": len(wrong_material),
    }
    if missing or extra or wrong_material:
        return failed(
            "INV_NEST_COMPLETE", KIND_INVARIANT, "排版结果与板件清单不一致", measured=measured,
            details={"missing": missing[:30], "unexpected": extra[:30], "wrong_material": wrong_material[:30]},
        )
    return passed("INV_NEST_COMPLETE", KIND_INVARIANT, f"{measured['placed']} 件板件全部排上板材，无遗漏无重复", measured=measured)


def check_nesting_grain(result: NestResult, panels: Sequence[Panel]) -> Check:
    """要求顺纹的板件不得旋转（板材纹理沿长度方向）。"""
    aligned = {panel.id for panel in panels if panel.grain_aligned}
    placements = [placement for layout in result.sheets for placement in layout.placements if placement.part_id in aligned]
    rotated = sorted(f"{placement.part_id}#{placement.instance}" for placement in placements if placement.rotated)
    measured = {"grain_aligned_placements": len(placements), "rotated": len(rotated)}
    if rotated:
        return failed("INV_NEST_GRAIN", KIND_INVARIANT, f"{len(rotated)} 件顺纹板件被旋转", measured=measured, details={"rotated": rotated[:30]})
    return passed("INV_NEST_GRAIN", KIND_INVARIANT, f"{len(placements)} 件顺纹板件均保持纹理方向", measured=measured)


def check_usage_reported(quote: Mapping[str, Any], nesting: NestResult, materials: Mapping[str, Material]) -> Check:
    """报价中的用料数字必须等于按排版几何重新汇总的结果。"""
    expected = {item.material_id: item.to_dict() for item in material_usage(nesting, materials)}
    reported = {item["material_id"]: item for item in quote["usage"]}
    problems: list[str] = []
    for material_id in sorted(set(expected) - set(reported)):
        problems.append(f"缺少板材 {material_id} 的用料")
    for material_id in sorted(set(reported) - set(expected)):
        problems.append(f"多出板材 {material_id} 的用料")
    for material_id in sorted(set(expected) & set(reported)):
        for key, value in expected[material_id].items():
            actual = reported[material_id][key]
            if isinstance(value, str):
                mismatch = actual != value
            else:
                mismatch = abs(Decimal(str(actual)) - Decimal(str(value))) > _AREA_TOLERANCE
            if mismatch:
                problems.append(f"{material_id}.{key}：报告 {actual}，按排版几何应为 {value}")
    measured = {"materials": len(expected), "mismatches": len(problems)}
    if problems:
        return failed("INV_USAGE_REPORTED", KIND_INVARIANT, f"用料汇总与排版几何有 {len(problems)} 处不符", measured=measured, details={"problems": problems[:30]})
    return passed("INV_USAGE_REPORTED", KIND_INVARIANT, f"{len(expected)} 种板材的用料与排版几何一致", measured=measured)


def check_cost_conservation(quote: Mapping[str, Any]) -> Check:
    """金额守恒：每行金额 = 数量 × 单价，各项合计逐级相加成立。"""
    totals = {key: Decimal(str(value)) for key, value in quote["totals"].items()}
    problems: list[str] = []
    subtotal = Decimal(0)
    for line in quote["lines"]:
        amount = Decimal(str(line["amount"]))
        expected = money(Decimal(str(line["quantity"])) * Decimal(str(line["unit_price"])))
        subtotal += amount
        if amount != expected:
            problems.append(f"{line['item_id']}：金额 {amount} ≠ 数量 × 单价 {expected}")
    identities = (
        ("成本小计 = Σ 明细", subtotal, totals["cost_subtotal"]),
        ("成本合计 = 成本小计 + 管理费", totals["cost_subtotal"] + totals["overhead"], totals["cost_total"]),
        ("不含税价 = 成本合计 + 毛利", totals["cost_total"] + totals["margin"], totals["price_excl_tax"]),
        ("报价总额 = 不含税价 + 税额", totals["price_excl_tax"] + totals["tax"], totals["total"]),
    )
    for label, expected, actual in identities:
        if expected != actual:
            problems.append(f"{label}：应为 {expected}，实际 {actual}")
    measured = {"lines": len(quote["lines"]), "total": str(totals["total"]), "problems": len(problems)}
    if problems:
        return failed("INV_COST_CONSERVATION", KIND_INVARIANT, f"报价金额有 {len(problems)} 处不守恒", measured=measured, details={"problems": problems})
    return passed("INV_COST_CONSERVATION", KIND_INVARIANT, f"{len(quote['lines'])} 行明细与各级合计逐项对得上", measured=measured)


def check_hardware_complete(quote: Mapping[str, Any]) -> Check:
    """设计中用到的五金都必须有报价，否则报价不完整。"""
    missing = list(quote["missing_hardware"])
    measured = {"missing": missing}
    if missing:
        return not_verified("INV_HARDWARE_COMPLETE", KIND_INVARIANT, "缺少以下五金报价，报价不完整：" + "、".join(missing), measured=measured)
    return passed("INV_HARDWARE_COMPLETE", KIND_INVARIANT, "设计中用到的五金均有报价", measured=measured)
