"""养老家具的不变量：部件几何自洽、开孔落位、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, hole_edge_distance, opening_edge_distance, shelf_capacity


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
        if not item.sheet_parts:
            problems.append({"item": item.id, "issue": "没有可排版的板材或人造石部件"})

        recomputed_flat = sum(part.area_m2 for part in item.sheet_parts)
        if abs(recomputed_flat - item.flat_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "部件面积与下料面积不一致"})
        for label, parts, area in (
            ("环保板", item.parts_of("eco_board"), item.eco_area_m2),
            ("防潮板", item.parts_of("moisture_board"), item.moisture_area_m2),
            ("人造石", item.stone_parts, item.stone_area_m2),
        ):
            if abs(sum(part.area_m2 for part in parts) - area) > 1e-9:
                problems.append({"item": item.id, "issue": f"{label}面积与部件面积不一致"})

        expected_board = 0.0
        expected_stone = 0.0
        for part in item.sheet_parts:
            material = item.material_of(part.material_id)
            if material is None:
                problems.append({"item": item.id, "part": part.key, "issue": "部件材料缺失"})
                continue
            weight = part.area_m2 * (material.thickness / 1000.0) * material.density
            if material.kind == "solid_surface":
                expected_stone += weight
            else:
                expected_board += weight
        if abs(expected_board - item.board_weight_kg) > 1e-6:
            problems.append({"item": item.id, "issue": "板材重量与面积×板厚×密度不一致"})
        if abs(expected_stone - item.stone_weight_kg) > 1e-6:
            problems.append({"item": item.id, "issue": "人造石重量与面积×板厚×密度不一致"})

        expected_aluminum = sum(part.length_m * part.mass_per_m for part in item.aluminum_parts)
        if abs(expected_aluminum - item.aluminum_weight_kg) > 1e-6:
            problems.append({"item": item.id, "issue": "铝合金重量与米数×每米重量不一致"})
        if abs(item.board_weight_kg + item.stone_weight_kg + item.aluminum_weight_kg - item.weight_kg) > 1e-6:
            problems.append({"item": item.id, "issue": "总重与分项重量之和不一致"})

        expected_cut = sum(part.perimeter_mm for part in item.parts)
        if abs(expected_cut - item.cut_length_mm) > 1e-6:
            problems.append({"item": item.id, "issue": "开料长度与部件周长不一致"})
        expected_edge = sum(part.edge_band_length_mm for part in item.parts)
        if abs(expected_edge - item.edge_band_length_mm) > 1e-6:
            problems.append({"item": item.id, "issue": "封边长度与封边边不一致"})

        parts = {part.id: part for part in item.parts}
        for hole in item.holes:
            part = parts.get(hole.part_id)
            if part is None:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔引用了不存在的部件"})
                continue
            if hole_edge_distance(hole, part) < -1e-9:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出所属部件"})
        for opening in item.openings:
            part = parts.get(opening.part_id)
            if part is None:
                problems.append({"item": item.id, "opening": opening.id, "issue": "开孔引用了不存在的部件"})
                continue
            if opening_edge_distance(opening, part) < -1e-9:
                problems.append({"item": item.id, "opening": opening.id, "issue": "开孔超出所属部件"})

        if item.structure == "table":
            knee = item.height - item.top_thickness - item.apron_height
            if abs(knee - item.knee_clearance) > 1e-9:
                problems.append({"item": item.id, "issue": "桌下净高与台面高、台面厚、横撑高不自洽"})
        if item.shelf_count > 0:
            capacity = shelf_capacity(item.material.kind, item.thickness)
            if abs(capacity - item.shelf_capacity_kg) > 1e-9:
                problems.append({"item": item.id, "issue": "层板承载与材料、板厚查表不一致"})
            if abs(item.shelf_count * capacity - item.cabinet_capacity_kg) > 1e-9:
                problems.append({"item": item.id, "issue": "整柜承载与层数×单层承载不一致"})
        if item.handrail is not None:
            bar = item.part("handrail_bar")
            if bar is None:
                problems.append({"item": item.id, "issue": "有扶手但没有扶手杆部件"})
            elif abs(bar.mass_per_m - item.handrail.mass_per_m) > 1e-9:
                problems.append({"item": item.id, "issue": "扶手杆每米重量与型材表不一致"})
            if item.handrail.mounted == "post" and item.part("handrail_post") is None:
                problems.append({"item": item.id, "issue": "立柱式扶手缺少立柱部件"})
        if item.weight_kg <= 0:
            problems.append({"item": item.id, "issue": "重量不为正"})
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
        f"{len(items)} 种单件的部件、开孔与重量自洽",
        measured={
            "items": len(items),
            "parts": sum(item.part_count for item in items),
            "pieces": sum(item.piece_count for item in items),
            "holes": sum(item.hole_count for item in items),
            "weight_kg": round(sum(item.weight_kg for item in items), 4),
        },
    )


def _instances(item: Item):
    for part in item.sheet_parts:
        for set_index in range(1, item.quantity + 1):
            for copy_index in range(1, part.quantity + 1):
                yield part, (set_index - 1) * part.quantity + copy_index


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {(part.id, instance) for item in items for part, instance in _instances(item)}
    placed: set[tuple[str, int]] = set()
    by_part = {part.id: part for item in items for part in item.sheet_parts}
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
        f"{len(expected)} 块板材与人造石部件全部排入 {len(result.sheets)} 张板",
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
    parts_weight = 0.0
    for item in items:
        for part in item.sheet_parts:
            material = item.material_of(part.material_id)
            if material is None:
                continue
            parts_weight += part.area_m2 * item.quantity * (material.thickness / 1000.0) * material.density
    if material_weight + _dec("0.0001") < _dec(str(parts_weight)):
        problems.append(
            {
                "issue": "材料重量小于下料部件重量",
                "material_kg": round(float(material_weight), 4),
                "parts_kg": round(parts_weight, 4),
            }
        )
    profile_length = sum(part.length_m * item.quantity for item in items for part in item.aluminum_parts)
    quoted_length = sum(_dec(row["quantity"]) for row in quote["auxiliary"])
    if quoted_length + _dec("0.0001") < _dec(str(profile_length)):
        problems.append(
            {
                "issue": "铝合金报价米数小于下料米数",
                "quoted_m": float(quoted_length),
                "parts_m": round(profile_length, 4),
            }
        )
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "parts_kg": round(parts_weight, 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量与铝合金米数覆盖下料用量",
        measured={
            "material_kg": float(material_weight),
            "parts_kg": round(parts_weight, 4),
            "aluminum_m": round(profile_length, 4),
        },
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
