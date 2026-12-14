"""排版结果的几何校验：与排版器实现无关，直接读 placement 坐标复核。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.evidence.model import KIND_INVARIANT, Check, failed, passed

from .guillotine import NestResult, sheet_area_breakdown
from .primitives import Rect, separation

_EPS = 1e-6
_AREA_TOLERANCE = Decimal("1e-6")  # mm²


def check_no_overlap(result: NestResult) -> Check:
    """同一张板材上任意两件之间至少隔一道锯缝。"""
    pairs = 0
    min_gap: float | None = None
    violations: list[dict[str, Any]] = []
    for layout in result.sheets:
        rects = [(p, Rect(p.x, p.y, p.length, p.width)) for p in layout.placements]
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                gap = separation(rects[i][1], rects[j][1])
                pairs += 1
                min_gap = gap if min_gap is None else min(min_gap, gap)
                if gap < result.kerf - _EPS:
                    violations.append(
                        {
                            "sheet": layout.index,
                            "a": f"{rects[i][0].part_id}#{rects[i][0].instance}",
                            "b": f"{rects[j][0].part_id}#{rects[j][0].instance}",
                            "gap_mm": round(gap, 6),
                        }
                    )
    measured = {"pairs_checked": pairs, "min_gap_mm": None if min_gap is None else round(min_gap, 6), "violations": len(violations)}
    if violations:
        return failed("INV_NEST_NO_OVERLAP", KIND_INVARIANT, f"{len(violations)} 对板件间距小于锯缝", threshold=result.kerf, measured=measured, details={"violations": violations[:20]})
    return passed("INV_NEST_NO_OVERLAP", KIND_INVARIANT, f"{pairs} 对板件均无重叠且间距不小于锯缝 {result.kerf:g} mm", threshold=result.kerf, measured=measured)


def check_inside_sheet(result: NestResult) -> Check:
    """每件都落在可用区内（板材四边各留余量）。"""
    min_margin: float | None = None
    violations: list[dict[str, Any]] = []
    for layout in result.sheets:
        for p in layout.placements:
            margin = min(p.x, p.y, layout.spec.length - (p.x + p.length), layout.spec.width - (p.y + p.width))
            min_margin = margin if min_margin is None else min(min_margin, margin)
            if margin < result.trim - _EPS:
                violations.append({"sheet": layout.index, "part": f"{p.part_id}#{p.instance}", "margin_mm": round(margin, 6)})
    measured = {"min_margin_mm": None if min_margin is None else round(min_margin, 6), "violations": len(violations)}
    if violations:
        return failed("INV_NEST_INSIDE_SHEET", KIND_INVARIANT, f"{len(violations)} 件超出可用区或侵入余量", threshold=result.trim, measured=measured, details={"violations": violations[:20]})
    return passed("INV_NEST_INSIDE_SHEET", KIND_INVARIANT, f"全部板件距板材边缘不小于余量 {result.trim:g} mm", threshold=result.trim, measured=measured)


def check_sheet_area_balance(result: NestResult) -> Check:
    """面积守恒：每张板材上 件 + 锯缝 + 余料 + 修边余量 = 板材面积，且余料不为负。"""
    total_sheet = 0.0
    total_parts = 0.0
    total_kerf = 0.0
    total_trim = 0.0
    total_offcut = 0.0
    violations: list[dict[str, Any]] = []
    for layout in result.sheets:
        areas = sheet_area_breakdown(layout, result.kerf, result.trim)
        balance = areas.parts + areas.kerf + areas.offcut + areas.trim - areas.sheet
        total_sheet += float(areas.sheet)
        total_parts += float(areas.parts)
        total_kerf += float(areas.kerf)
        total_trim += float(areas.trim)
        total_offcut += float(areas.offcut)
        if balance != 0 or areas.offcut < -_AREA_TOLERANCE:
            violations.append({"sheet": layout.index, "balance_mm2": float(balance), "offcut_mm2": float(areas.offcut)})
    measured = {
        "sheet_area_m2": round(total_sheet / 1e6, 6),
        "parts_area_m2": round(total_parts / 1e6, 6),
        "kerf_area_m2": round(total_kerf / 1e6, 6),
        "trim_area_m2": round(total_trim / 1e6, 6),
        "offcut_area_m2": round(total_offcut / 1e6, 6),
    }
    if violations:
        return failed("INV_SHEET_AREA_BALANCE", KIND_INVARIANT, f"{len(violations)} 张板材的面积分解不守恒", measured=measured, details={"violations": violations})
    return passed("INV_SHEET_AREA_BALANCE", KIND_INVARIANT, f"{len(result.sheets)} 张板材的面积分解均守恒（件 + 锯缝 + 余料 + 余量 = 板材）", measured=measured)
