"""电气成套/配电柜的不变量：板件自洽、元件落位、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.checks import nesting_complete, sheet_accounting_problems
from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, Part, hole_edge_distance


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def _mount_surface(item: Item) -> Part | None:
    for key in ("mounting_plate", "front_panel"):
        part = item.part(key)
        if part is not None:
            return part
    return None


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
            problems.append({"item": item.id, "issue": "没有下料板件"})
        recomputed = sum(part.area_m2 for part in item.parts)
        if abs(recomputed - item.flat_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "板件面积与展开面积不一致"})
        parts = {part.id: part for part in item.parts}
        for hole in item.holes:
            part = parts.get(hole.part_id)
            if part is None:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔引用了不存在的板件"})
                continue
            if hole_edge_distance(hole, part) < -1e-9:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出所属板件"})
        for component in item.components:
            surface = parts["%s-door" % item.id] if component.mounted_on == "door" else _mount_surface(item)
            if surface is None:
                problems.append({"item": item.id, "component": component.id, "issue": "找不到安装面"})
                continue
            if (
                component.x < -1e-9
                or component.y < -1e-9
                or component.x + component.width > surface.length + 1e-9
                or component.y + component.height > surface.width + 1e-9
            ):
                problems.append({"item": item.id, "component": component.id, "issue": "元件超出安装面"})
        if item.weight_kg + 1e-9 < item.panel_weight_kg:
            problems.append({"item": item.id, "issue": "总重小于柜体板件重量"})
        expected_paint = 2.0 * item.flat_area_m2 if item.finish == "powder" else 0.0
        if abs(item.paint_area_m2 - expected_paint) > 1e-6:
            problems.append({"item": item.id, "issue": "喷涂面积与表面处理不一致"})
        if item.busbar.weight_kg <= 0:
            problems.append({"item": item.id, "issue": "铜排重量不为正"})
        if item.bend_length_mm <= 0 and item.structure != "busway":
            problems.append({"item": item.id, "issue": "柜体没有折弯线"})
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
        f"{len(items)} 种单件的板件、元件与开孔自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "components": sum(item.component_count for item in items),
            "holes": sum(len(item.holes) for item in items),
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
        unknown_issue="排版中出现未知板件",
        size_issue="排版尺寸与下料尺寸不一致",
        unit="块下料板件",
        sheet_unit="张板",
    )


def check_material_accounting(quote: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> Check:
    problems = sheet_accounting_problems(quote, nesting)
    material_weight = sum(_dec(row["weight_kg"]) for row in quote["materials"])
    panel_weight = sum(_dec(item.panel_weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < panel_weight:
        problems.append({"issue": "材料重量小于柜体板件重量"})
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
        "板材张数与排版一致，材料重量覆盖柜体板件重量",
        measured={"material_kg": float(material_weight), "panels_kg": round(float(panel_weight), 4)},
    )
