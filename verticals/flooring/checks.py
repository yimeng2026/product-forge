"""地板/木饰面的不变量：片数与面积自洽、部件几何可复算、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, piece_count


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
        net, order = piece_count(item.coverage_m2, item.piece_area_m2, item.waste_rate)
        if item.pieces != net:
            problems.append({"item": item.id, "issue": "净片数与面积反算不一致", "expected": net, "actual": item.pieces})
        if item.order_pieces != order:
            problems.append({"item": item.id, "issue": "订货片数与损耗不一致", "expected": order, "actual": item.order_pieces})
        for part in item.parts:
            if part.quantity != item.order_pieces:
                problems.append(
                    {
                        "item": item.id,
                        "part": part.key,
                        "issue": "部件片数与订货片数不一致",
                        "expected": item.order_pieces,
                        "actual": part.quantity,
                    }
                )
            if part.length <= 0 or part.width <= 0:
                problems.append({"item": item.id, "part": part.key, "issue": "部件尺寸不为正"})
        recomputed = sum(part.area_m2 for part in item.parts)
        if abs(recomputed - item.order_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "部件面积与订货面积不一致"})
        if abs(sum(part.perimeter_mm for part in item.parts) - item.cut_length_mm) > 1e-6:
            problems.append({"item": item.id, "issue": "切割长度与部件周长不一致"})
        if abs(sum(part.groove_length_mm for part in item.parts) - item.groove_length_mm) > 1e-6:
            problems.append({"item": item.id, "issue": "开槽长度与部件槽边不一致"})
        if abs(sum(part.edge_band_length_mm for part in item.parts) - item.edge_band_length_mm) > 1e-6:
            problems.append({"item": item.id, "issue": "封边长度与部件封边边不一致"})
        if abs(sum(part.chamfer_length_mm for part in item.parts) - item.chamfer_length_mm) > 1e-6:
            problems.append({"item": item.id, "issue": "倒角长度与部件倒角边不一致"})
        expected_uv = item.order_area_m2 if item.surface == "uv" else 0.0
        if abs(item.uv_area_m2 - expected_uv) > 1e-6:
            problems.append({"item": item.id, "issue": "UV 面积与表面处理不一致"})
        if item.weight_kg <= 0:
            problems.append({"item": item.id, "issue": "重量不为正"})
        if item.joint == "none" and item.groove_length_mm > 0:
            problems.append({"item": item.id, "issue": "无接缝品类却有开槽长度"})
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
        f"{len(items)} 种单件的片数、部件与工艺长度自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "order_pieces": sum(item.order_pieces for item in items),
        },
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {
        (part.id, instance)
        for item in items
        for part in item.parts
        for instance in range(1, item.quantity * part.quantity + 1)
    }
    placed: set[tuple[str, int]] = set()
    by_part = {part.id: part for item in items for part in item.parts}
    problems: list[dict[str, Any]] = []
    for layout in result.sheets:
        for placement in layout.placements:
            key = (placement.part_id, placement.instance)
            if key in placed:
                problems.append({"part": placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(key)
            part = by_part.get(placement.part_id)
            if part is None:
                problems.append({"part": placement.part_id, "issue": "排版中出现未知部件"})
                continue
            sizes = sorted([placement.length, placement.width])
            expected_sizes = sorted([part.length, part.width])
            if any(abs(a - b) > 1e-6 for a, b in zip(sizes, expected_sizes)):
                problems.append({"part": part.id, "issue": "排版尺寸与下料尺寸不一致"})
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
        f"{len(expected)} 块部件全部排入 {len(result.sheets)} 张板",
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
            problems.append({"material": material_id, "issue": "板材张数与排版不一致", "quoted": row["sheets"], "nested": count})
    material_weight = sum(_dec(row["weight_kg"]) for row in quote["materials"])
    parts_weight = sum(_dec(item.weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < parts_weight:
        problems.append({"issue": "材料重量小于部件重量"})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "parts_kg": round(float(parts_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量覆盖部件重量",
        measured={"material_kg": float(material_weight), "parts_kg": round(float(parts_weight), 4)},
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
