"""医疗家具的不变量：部件与孔位自洽、排版完整、用料与成本守恒。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.checks import nesting_complete, sheet_accounting_problems
from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, hole_edge_distance, opening_edge_distance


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
        recomputed = sum(part.area_m2 for part in item.sheet_parts)
        if abs(recomputed - item.flat_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "部件面积与展开面积不一致"})
        parts = {part.id: part for part in item.parts}
        for part in item.parts:
            if item.material_of(part.material_id) is None:
                problems.append({"item": item.id, "part": part.key, "issue": "部件引用了不存在的材料"})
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
        weight = item.aluminum_weight_kg
        for part in item.sheet_parts:
            material = item.material_of(part.material_id)
            if material is None:
                continue
            weight += part.area_m2 * (material.thickness / 1000.0) * material.density
        if abs(weight - item.weight_kg) > 1e-6:
            problems.append({"item": item.id, "issue": "重量与面积 × 板厚 × 密度不一致"})
        if item.hinge_count != item.hinges_per_door * item.door_count:
            problems.append({"item": item.id, "issue": "铰链数与门数不一致"})
        gaps = [gap for gap, count in ((item.door_gap, item.door_count), (item.drawer_gap, item.drawer_count)) if count > 0]
        expected_gap = max(gaps) if gaps else 0.0
        if abs(expected_gap - item.visible_gap_mm) > 1e-9:
            problems.append({"item": item.id, "issue": "可视缝隙与门缝、抽屉缝不一致"})
        if item.door_count > 0 and item.door_part is None:
            problems.append({"item": item.id, "issue": "有门却没有门板部件"})
        if item.drawer_count > 0 and item.part("drawer_front") is None:
            problems.append({"item": item.id, "issue": "有抽屉却没有抽屉面板部件"})
        if item.utility_hole_count > 0 and len([hole for hole in item.holes if hole.kind == "utility"]) != item.utility_hole_count:
            problems.append({"item": item.id, "issue": "水电孔数量与声明不一致"})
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
        f"{len(items)} 种单件的部件、孔位与重量自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "holes": sum(len(item.holes) for item in items),
            "openings": sum(len(item.openings) for item in items),
        },
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected: set[tuple[str, int]] = set()
    by_part: dict[str, Any] = {}
    for item in items:
        for part in item.sheet_parts:
            by_part[part.id] = part
            for set_index in range(1, item.quantity + 1):
                for copy_index in range(1, part.quantity + 1):
                    expected.add((part.id, (set_index - 1) * part.quantity + copy_index))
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
    quoted = {row["material_id"]: row for row in quote["materials"]}

    parts_area: dict[str, float] = {}
    parts_weight: dict[str, float] = {}
    for item in items:
        for part in item.sheet_parts:
            material = item.material_of(part.material_id)
            if material is None:
                continue
            parts_area[material.id] = parts_area.get(material.id, 0.0) + part.area_m2 * item.quantity
            parts_weight[material.id] = parts_weight.get(material.id, 0.0) + (
                part.area_m2 * item.quantity * (material.thickness / 1000.0) * material.density
            )
    for material_id, area in sorted(parts_area.items()):
        row = quoted.get(material_id)
        if row is None:
            problems.append({"material": material_id, "issue": "部件用到但报价未列出"})
            continue
        if float(row["area_m2"]) + 1e-6 < area:
            problems.append({"material": material_id, "issue": "报价面积小于部件面积", "quoted": row["area_m2"], "parts": round(area, 4)})
        if float(row["weight_kg"]) + 1e-6 < parts_weight[material_id]:
            problems.append(
                {
                    "material": material_id,
                    "issue": "报价重量小于部件重量",
                    "quoted": row["weight_kg"],
                    "parts": round(parts_weight[material_id], 4),
                }
            )
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"materials": len(quoted)},
            details={"issues": problems[:20]},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，报价面积与重量覆盖全部下料部件",
        measured={"materials": len(quoted)},
    )
