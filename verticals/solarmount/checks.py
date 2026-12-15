"""光伏支架的不变量：构件自洽、孔位落板、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, hole_edge_distance, min_hole_pitch, section_of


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
            problems.append({"item": item.id, "issue": "没有下料构件"})
        if not item.plate_parts:
            problems.append({"item": item.id, "issue": "没有钢板件，无法出 DXF 与排版"})
        recomputed = sum(part.area_m2 * part.quantity for part in item.plate_parts)
        if abs(recomputed - item.plate_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "钢板面积与部件不一致"})
        recomputed_weight = sum(part.weight_kg * part.quantity for part in item.parts)
        if abs(recomputed_weight - item.weight_kg) > 1e-6:
            problems.append({"item": item.id, "issue": "重量与构件重量之和不一致"})
        for part in item.parts:
            if part.is_plate:
                if part.length <= 0 or part.width <= 0 or part.thickness <= 0:
                    problems.append({"item": item.id, "part": part.id, "issue": "钢板件尺寸不为正"})
                for hole in part.holes:
                    if hole_edge_distance(hole, part) < -1e-9:
                        problems.append({"item": item.id, "part": part.id, "hole": hole.id, "issue": "孔超出板件"})
                if len(part.holes) >= 2 and min_hole_pitch(part) <= 0:
                    problems.append({"item": item.id, "part": part.id, "issue": "孔间距不为正"})
            else:
                if part.section is None:
                    problems.append({"item": item.id, "part": part.id, "issue": "型钢件缺少截面"})
                    continue
                section = section_of(part.section)
                if abs(part.thickness - section.thickness) > 1e-9:
                    problems.append({"item": item.id, "part": part.id, "issue": "型钢件板厚与截面不一致"})
                if part.weight_kg <= 0:
                    problems.append({"item": item.id, "part": part.id, "issue": "型钢件重量不为正"})
        if item.foundation is not None:
            expected = item.foundation.length * item.foundation.width * item.foundation.depth / 1e9
            if abs(expected - item.concrete_volume_m3) > 1e-9:
                problems.append({"item": item.id, "issue": "基础体积与尺寸不一致"})
        expected_bolts = sum(len(part.holes) * part.quantity for part in item.plate_parts)
        if expected_bolts != item.bolt_count:
            problems.append({"item": item.id, "issue": "螺栓孔数与板件孔数不一致"})
        if item.galvanized_area_m2 < 0:
            problems.append({"item": item.id, "issue": "镀锌面积为负"})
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
        f"{len(items)} 种单件的构件、孔位与基础自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "plate_parts": sum(len(item.plate_parts) for item in items),
            "holes": sum(item.bolt_count for item in items),
        },
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {
        (part.id, instance)
        for item in items
        for part in item.plate_parts
        for instance in range(1, item.quantity * part.quantity + 1)
    }
    by_part = {part.id: part for item in items for part in item.plate_parts}
    placed: set[tuple[str, int]] = set()
    problems: list[dict[str, Any]] = []
    for layout in result.sheets:
        for placement in layout.placements:
            key = (placement.part_id, placement.instance)
            if key in placed:
                problems.append({"part": placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(key)
            part = by_part.get(placement.part_id)
            if part is None:
                problems.append({"part": placement.part_id, "issue": "排版中出现未知板件"})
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
        f"{len(expected)} 块钢板件全部排入 {len(result.sheets)} 张板",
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
    plate_weight = sum(_dec(item.plate_weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < plate_weight:
        problems.append({"issue": "材料重量小于钢板件重量", "material_kg": float(material_weight), "plate_kg": float(plate_weight)})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "plate_kg": round(float(plate_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量覆盖钢板件重量",
        measured={"material_kg": float(material_weight), "plate_kg": round(float(plate_weight), 4)},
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
