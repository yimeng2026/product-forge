"""酒店家具的不变量：部件与饰面自洽、盆孔落位、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.checks import nesting_complete, sheet_accounting_problems
from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, hole_edge_distance

TOL = 1e-6


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def check_items(items: Sequence[Item], design: Mapping[str, Any]) -> Check:
    problems: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if item.id in seen:
            problems.append({"item": item.id, "issue": "编号重复"})
        seen.add(item.id)
        if item.quantity < 1:
            problems.append({"item": item.id, "issue": "数量小于 1"})
        if not item.parts:
            problems.append({"item": item.id, "issue": "没有下料部件"})
        recomputed = sum(part.area_m2 for part in item.parts)
        if abs(recomputed - item.flat_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "部件面积与展开面积不一致"})
        veneer = sum(part.veneer_area_m2 for part in item.parts)
        if abs(veneer - item.veneer_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "饰面面积与部件贴面面数不一致"})
        parts = {part.id: part for part in item.parts}
        for hole in item.holes:
            part = parts.get(hole.part_id)
            if part is None:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔引用了不存在的部件"})
                continue
            if hole_edge_distance(hole, part) < -1e-9:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出所属部件"})
        top = item.part("countertop")
        for opening in item.openings:
            part = parts.get(opening.part_id)
            if part is None:
                problems.append({"item": item.id, "opening": opening.id, "issue": "开孔引用了不存在的部件"})
                continue
            if (
                opening.x < -1e-9
                or opening.y < -1e-9
                or opening.x + opening.width > part.length + 1e-9
                or opening.y + opening.height > part.width + 1e-9
            ):
                problems.append({"item": item.id, "opening": opening.id, "issue": "开孔超出部件"})
        if item.basin is not None:
            if top is None:
                problems.append({"item": item.id, "issue": "没有台面却声明了洗手盆"})
            elif not item.openings:
                problems.append({"item": item.id, "issue": "洗手台缺少盆孔"})
            elif abs(item.openings[0].area_m2 - item.basin.area_m2) > 1e-9:
                problems.append({"item": item.id, "issue": "盆孔面积与洗手盆声明不一致"})
        elif item.openings:
            problems.append({"item": item.id, "issue": "没有洗手盆却开了矩形孔"})
        expected_edge = sum(part.edge_length_mm for part in item.parts)
        if abs(expected_edge - item.edge_length_mm) > 1e-9:
            problems.append({"item": item.id, "issue": "封边长度与部件尺寸不一致"})
        if item.weight_kg + 1e-9 < item.panel_weight_kg:
            problems.append({"item": item.id, "issue": "总重小于板件重量"})
        if item.rack is not None:
            expected_span = item.width - 120.0
            if abs(item.rack.span - expected_span) > TOL:
                problems.append({"item": item.id, "issue": "行李架跨距与外形宽度不一致"})
            if item.rack.deflection <= 0:
                problems.append({"item": item.id, "issue": "行李架挠度不为正"})
        for part in item.parts:
            if part.material_id not in item.materials:
                problems.append({"item": item.id, "part": part.key, "issue": "部件材料未在单件材料表中声明"})
    if problems:
        return failed(
            "INV_ITEMS",
            KIND_INVARIANT,
            f"{len(problems)} 处单件几何问题",
            measured={"problems": len(problems)},
            details={"issues": problems[:20]},
        )
    return passed(
        "INV_ITEMS",
        KIND_INVARIANT,
        f"{len(items)} 种单件的部件、饰面与开孔自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "holes": sum(len(item.holes) for item in items),
            "openings": sum(len(item.openings) for item in items),
        },
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {(part.id, index) for item in items for index in range(1, item.quantity + 1) for part in item.parts}
    by_part = {part.id: part for item in items for part in item.parts}
    return nesting_complete(
        result,
        expected,
        by_part,
        lambda part: (part.length, part.width),
        key="part",
        unknown_issue="排版中出现未知部件",
        size_issue="排版尺寸与下料尺寸不一致",
        unit="块下料部件",
        sheet_unit="张板",
    )


def check_material_accounting(quote: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> Check:
    problems = sheet_accounting_problems(quote, nesting)
    material_weight = sum(_dec(row["weight_kg"]) for row in quote["materials"])
    panel_weight = sum(_dec(item.panel_weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < panel_weight:
        problems.append({"issue": "材料重量小于板件重量"})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "panels_kg": round(float(panel_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量覆盖板件重量",
        measured={"material_kg": float(material_weight), "panels_kg": round(float(panel_weight), 4)},
    )
