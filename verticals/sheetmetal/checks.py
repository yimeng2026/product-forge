"""钣金垂直的不变量：零件几何自洽、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Part
from .process import develop


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def check_parts(parts: Sequence[Part], design: Mapping[str, Any]) -> Check:
    problems: list[dict[str, Any]] = []
    seen: set[str] = set()
    for part in parts:
        if part.id in seen:
            problems.append({"part": part.id, "issue": "编号重复"})
        seen.add(part.id)
        if part.quantity < 1:
            problems.append({"part": part.id, "issue": "数量小于 1"})
        if part.flat_width <= 0 or part.flat_height <= 0:
            problems.append({"part": part.id, "issue": "展开尺寸不为正"})
        recomputed = develop(
            part.width,
            part.height,
            [(bend.edge, bend.height, bend.angle) for bend in part.bends],
            part.radius,
            part.thickness,
        )
        if abs(recomputed[0] - part.flat_width) > 1e-6 or abs(recomputed[1] - part.flat_height) > 1e-6:
            problems.append(
                {
                    "part": part.id,
                    "issue": "展开尺寸与折弯参数不一致",
                    "expected": [round(recomputed[0], 3), round(recomputed[1], 3)],
                    "actual": [round(part.flat_width, 3), round(part.flat_height, 3)],
                }
            )
        x0, y0, x1, y1 = part.main_face
        for hole in part.holes:
            radius = hole.radius
            if hole.flat_x - radius < x0 - 1e-6 or hole.flat_x + radius > x1 + 1e-6:
                problems.append({"part": part.id, "hole": hole.id, "issue": "孔超出主面横向范围"})
            if hole.flat_y - radius < y0 - 1e-6 or hole.flat_y + radius > y1 + 1e-6:
                problems.append({"part": part.id, "hole": hole.id, "issue": "孔超出主面纵向范围"})
    if problems:
        return failed(
            "INV_PARTS",
            KIND_INVARIANT,
            f"{len(problems)} 处零件几何问题",
            measured={"problems": len(problems)},
            details={"issues": problems[:20]},
        )
    return passed(
        "INV_PARTS",
        KIND_INVARIANT,
        f"{len(parts)} 种零件的展开尺寸、孔位与折弯参数自洽",
        measured={"parts": len(parts), "holes": sum(len(part.holes) for part in parts)},
    )


def check_nesting_complete(result: NestResult, parts: Sequence[Part]) -> Check:
    expected = {(part.id, instance) for part in parts for instance in range(1, part.quantity + 1)}
    placed: set[tuple[str, int]] = set()
    problems: list[dict[str, Any]] = []
    by_id = {part.id: part for part in parts}
    for layout in result.sheets:
        for placement in layout.placements:
            key = (placement.part_id, placement.instance)
            if key in placed:
                problems.append({"part": placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(key)
            part = by_id.get(placement.part_id)
            if part is None:
                problems.append({"part": placement.part_id, "issue": "排版中出现未知零件"})
                continue
            sizes = sorted([placement.length, placement.width])
            expected_sizes = sorted([part.flat_width, part.flat_height])
            if any(abs(a - b) > 1e-6 for a, b in zip(sizes, expected_sizes)):
                problems.append({"part": part.id, "issue": "排版尺寸与展开尺寸不一致"})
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
        f"{len(expected)} 件全部排入 {len(result.sheets)} 张板",
        measured={"expected": len(expected), "placed": len(placed), "sheets": len(result.sheets)},
    )


def check_material_accounting(quote: Mapping[str, Any], parts: Sequence[Part], nesting: Mapping[str, Any]) -> Check:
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
    part_weight = sum(_dec(part.weight_kg) * part.quantity for part in parts)
    if material_weight + _dec("0.0001") < part_weight:
        problems.append({"issue": "材料重量小于零件重量", "material_kg": float(material_weight), "parts_kg": float(part_weight)})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "parts_kg": round(float(part_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量覆盖零件重量",
        measured={"material_kg": float(material_weight), "parts_kg": round(float(part_weight), 4)},
    )


def check_cost_conservation(quote: Mapping[str, Any]) -> Check:
    problems: list[str] = []
    line_sum = sum(_dec(line["amount"]) for line in quote["lines"])
    if abs(line_sum - _dec(quote["direct_cost"])) > _dec("0.01"):
        problems.append(f"直接成本 {quote['direct_cost']} 与明细合计 {line_sum} 不一致")
    total = _dec(quote["direct_cost"]) + _dec(quote["overhead"]) + _dec(quote["margin"]) + _dec(quote["tax"])
    if abs(total - _dec(quote["total"])) > _dec("0.01"):
        problems.append(f"合计 {quote['total']} 与分项之和 {total} 不一致")
    for line in quote["lines"]:
        if _dec(line["amount"]) < 0:
            problems.append(f"计价行 {line['id']} 金额为负")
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
