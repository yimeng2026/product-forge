"""包装/纸箱垂直的不变量：展开自洽、排版完整、用纸与金额守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.checks import nesting_complete, sheet_accounting_problems
from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item
from .process import blank_of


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
        width, height, creases = blank_of(
            item.category, item.width, item.depth, item.height, glue_tab=item.glue_tab, flap=item.flap
        )
        if abs(width - item.blank_width) > 1e-6 or abs(height - item.blank_height) > 1e-6:
            problems.append({"item": item.id, "issue": "展开尺寸与品类、输入尺寸不一致"})
        if len(creases) != len(item.creases):
            problems.append({"item": item.id, "issue": "压痕数量与展开方式不一致"})
        for crease in item.creases:
            limit = item.blank_width if crease.orientation == "v" else item.blank_height
            if crease.offset <= 0 or crease.offset >= limit:
                problems.append({"item": item.id, "issue": "压痕线超出展开范围", "offset_mm": crease.offset})
        if item.print_colors > 0 and item.print_area_m2 > item.blank_area_m2 + 1e-9:
            problems.append({"item": item.id, "issue": "印刷面积超过展开面积"})
        if item.blank_area_m2 * item.material.grammage / 1000.0 <= 0:
            problems.append({"item": item.id, "issue": "单件重量不为正"})
    if problems:
        return failed(
            "INV_ITEMS", KIND_INVARIANT, f"{len(problems)} 处单件展开问题", measured={"problems": len(problems)}, details={"issues": problems[:20]}
        )
    return passed(
        "INV_ITEMS",
        KIND_INVARIANT,
        f"{len(items)} 种单件的展开尺寸、压痕与印刷面积自洽",
        measured={"items": len(items), "creases": sum(len(item.creases) for item in items)},
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {(item.id, index) for item in items for index in range(1, item.quantity + 1)}
    by_id = {item.id: item for item in items}
    return nesting_complete(
        result,
        expected,
        by_id,
        lambda item: (item.blank_width, item.blank_height),
        key="item",
        unknown_issue="排版中出现未知单件",
        size_issue="排版尺寸与展开尺寸不一致",
        unit="件",
        sheet_unit="张纸板",
    )


def check_material_accounting(quote: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> Check:
    problems = sheet_accounting_problems(quote, nesting, sheet_issue="纸板张数与排版不一致")
    material_weight = sum(_dec(row["weight_kg"]) for row in quote["materials"])
    item_weight = sum(_dec(item.weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < item_weight:
        problems.append({"issue": "纸板重量小于单件重量"})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用纸不守恒",
            measured={"material_kg": float(material_weight), "items_kg": round(float(item_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "纸板张数与排版一致，纸板重量覆盖单件重量",
        measured={"material_kg": float(material_weight), "items_kg": round(float(item_weight), 4)},
    )
