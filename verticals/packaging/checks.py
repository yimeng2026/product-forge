"""包装/纸箱垂直的不变量：展开自洽、排版完整、用纸与金额守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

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
    placed: set[tuple[str, int]] = set()
    by_id = {item.id: item for item in items}
    problems: list[dict[str, Any]] = []
    for layout in result.sheets:
        for placement in layout.placements:
            key = (placement.part_id, placement.instance)
            if key in placed:
                problems.append({"item": placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(key)
            item = by_id.get(placement.part_id)
            if item is None:
                problems.append({"item": placement.part_id, "issue": "排版中出现未知单件"})
                continue
            sizes = sorted([placement.length, placement.width])
            expected_sizes = sorted([item.blank_width, item.blank_height])
            if any(abs(a - b) > 1e-6 for a, b in zip(sizes, expected_sizes)):
                problems.append({"item": item.id, "issue": "排版尺寸与展开尺寸不一致"})
    missing = sorted(expected - placed)
    extra = sorted(placed - expected)
    if missing or extra or result.unplaced or problems:
        return failed(
            "INV_NESTING_COMPLETE",
            KIND_INVARIANT,
            f"排版不完整：缺 {len(missing)} 件、多 {len(extra)} 件、无法摆放 {len(result.unplaced)} 件",
            measured={"expected": len(expected), "placed": len(placed)},
            details={"missing": missing[:10], "extra": extra[:10], "problems": problems[:10]},
        )
    return passed(
        "INV_NESTING_COMPLETE",
        KIND_INVARIANT,
        f"{len(expected)} 件全部排入 {len(result.sheets)} 张纸板",
        measured={"expected": len(expected), "placed": len(placed), "sheets": len(result.sheets)},
    )


def check_material_accounting(quote: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> Check:
    problems: list[dict[str, Any]] = []
    sheet_counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        sheet_counts[sheet["material_id"]] = sheet_counts.get(sheet["material_id"], 0) + 1
    quoted = {row["material_id"]: row for row in quote["materials"]}
    for material_id, count in sheet_counts.items():
        row = quoted.get(material_id)
        if row is None:
            problems.append({"material": material_id, "issue": "排版用到但报价未列出"})
        elif row["sheets"] != count:
            problems.append({"material": material_id, "issue": "纸板张数与排版不一致", "quoted": row["sheets"], "nested": count})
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


def check_cost_conservation(quote: Mapping[str, Any]) -> Check:
    problems: list[str] = []
    line_sum = sum(_dec(line["amount"]) for line in quote["lines"])
    if abs(line_sum - _dec(quote["direct_cost"])) > _dec("0.01"):
        problems.append(f"直接成本与明细合计不一致（{quote['direct_cost']} vs {line_sum}）")
    total = _dec(quote["direct_cost"]) + _dec(quote["overhead"]) + _dec(quote["margin"]) + _dec(quote["tax"])
    if abs(total - _dec(quote["total"])) > _dec("0.01"):
        problems.append(f"合计与分项之和不一致（{quote['total']} vs {total}）")
    if problems:
        return failed(
            "INV_COST_CONSERVATION",
            KIND_INVARIANT,
            f"{len(problems)} 处报价不守恒",
            measured={"lines_total": float(line_sum), "total": quote["total"]},
            details={"issues": problems},
        )
    return passed(
        "INV_COST_CONSERVATION",
        KIND_INVARIANT,
        "明细合计等于直接成本，分项之和等于报价合计",
        measured={"lines_total": float(line_sum), "total": quote["total"]},
    )
