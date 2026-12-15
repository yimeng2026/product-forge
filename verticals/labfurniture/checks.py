"""实验室家具的不变量：部件自洽、水电孔与水槽落位、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, hole_edge_distance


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
        if abs(item.worktop_area_m2 + item.body_area_m2 - item.flat_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "台面与柜体面积之和不等于总面积"})
        parts = {part.id: part for part in item.parts}
        for hole in item.holes:
            part = parts.get(hole.part_id)
            if part is None:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔引用了不存在的部件"})
                continue
            if hole_edge_distance(hole, part) < -1e-9:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出所属部件"})
        worktop = item.part("worktop")
        if item.utilities and worktop is None:
            problems.append({"item": item.id, "issue": "没有台面却开了水电孔"})
        for utility in item.utilities:
            if worktop is None:
                continue
            if (
                utility.x - utility.diameter / 2 < -1e-9
                or utility.y - utility.diameter / 2 < -1e-9
                or utility.x + utility.diameter / 2 > worktop.length + 1e-9
                or utility.y + utility.diameter / 2 > worktop.width + 1e-9
            ):
                problems.append({"item": item.id, "issue": "水电孔超出台面"})
        if item.sink is not None:
            if worktop is None:
                problems.append({"item": item.id, "issue": "没有台面却开了水槽"})
            elif item.sink.width >= worktop.length or item.sink.height >= worktop.width:
                problems.append({"item": item.id, "issue": "水槽超出台面"})
        expected_edge = sum(part.edge_length_mm for part in item.parts)
        if abs(expected_edge - item.edge_length_mm) > 1e-9:
            problems.append({"item": item.id, "issue": "封边长度与部件尺寸不一致"})
        if item.weight_kg + 1e-9 < item.panel_weight_kg:
            problems.append({"item": item.id, "issue": "总重小于板材重量"})
        if item.airflow is not None and item.face_velocity <= 0:
            problems.append({"item": item.id, "issue": "排风面风速不为正"})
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
        f"{len(items)} 种单件的部件、开孔与排风参数自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "holes": sum(len(item.holes) for item in items),
        },
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {(part.id, index) for item in items for index in range(1, item.quantity + 1) for part in item.parts}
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
        f"{len(expected)} 个下料部件全部排入 {len(result.sheets)} 张板",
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
    panel_weight = sum(_dec(item.panel_weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < panel_weight:
        problems.append({"issue": "材料重量小于板材重量"})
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
        "板材张数与排版一致，材料重量覆盖板材重量",
        measured={"material_kg": float(material_weight), "panels_kg": round(float(panel_weight), 4)},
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
