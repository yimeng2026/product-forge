"""标识/亚克力垂直的不变量：几何自洽、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.checks import nesting_complete, sheet_accounting_problems
from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item
from .process import develop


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
        recomputed = develop(
            item.width,
            item.height,
            [(bend.edge, bend.height, bend.angle) for bend in item.bends],
            item.radius,
            item.material.thickness,
        )
        if abs(recomputed[0] - item.flat_width) > 1e-6 or abs(recomputed[1] - item.flat_height) > 1e-6:
            problems.append({"item": item.id, "issue": "展开尺寸与折弯参数不一致"})
        if item.engrave_length < 0 or item.uv_area_m2 < 0 or item.glue_length_mm < 0:
            problems.append({"item": item.id, "issue": "工艺参数为负"})
        if item.uv_area_m2 > item.flat_area_m2 + 1e-9:
            problems.append({"item": item.id, "issue": "UV 面积超过展开面积"})
        x0, y0, x1, y1 = item.main_face
        for hole in item.holes:
            if hole.flat_x - hole.radius < x0 - 1e-6 or hole.flat_x + hole.radius > x1 + 1e-6:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出主面横向范围"})
            if hole.flat_y - hole.radius < y0 - 1e-6 or hole.flat_y + hole.radius > y1 + 1e-6:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出主面纵向范围"})
    if problems:
        return failed("INV_ITEMS", KIND_INVARIANT, f"{len(problems)} 处单件几何问题", measured={"problems": len(problems)}, details={"issues": problems[:20]})
    return passed(
        "INV_ITEMS",
        KIND_INVARIANT,
        f"{len(items)} 种单件的展开尺寸、孔与工艺参数自洽",
        measured={"items": len(items), "holes": sum(len(item.holes) for item in items)},
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {(item.id, index) for item in items for index in range(1, item.quantity + 1)}
    by_id = {item.id: item for item in items}
    return nesting_complete(
        result,
        expected,
        by_id,
        lambda item: (item.flat_width, item.flat_height),
        key="item",
        unknown_issue="排版中出现未知单件",
        size_issue="排版尺寸与展开尺寸不一致",
        unit="件",
        sheet_unit="张板",
    )


def check_material_accounting(quote: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> Check:
    problems = sheet_accounting_problems(quote, nesting)
    material_weight = sum(_dec(row["weight_kg"]) for row in quote["materials"])
    item_weight = sum(_dec(item.weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < item_weight:
        problems.append({"issue": "材料重量小于单件重量"})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "items_kg": round(float(item_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量覆盖单件重量",
        measured={"material_kg": float(material_weight), "items_kg": round(float(item_weight), 4)},
    )
