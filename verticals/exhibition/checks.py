"""展陈/展台的不变量：模块自洽、排版完整、用料守恒与报价守恒。"""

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
            problems.append({"item": item.id, "issue": "没有下料模块"})
        if not item.usages:
            problems.append({"item": item.id, "issue": "没有用料记录"})
        recomputed = sum(part.area_m2 for part in item.parts)
        if abs(recomputed - item.flat_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "模块面积与展开面积不一致"})
        materials = {material.id: material for material in item.materials.values()}
        kinds = [usage.material.kind for usage in item.usages]
        if len(kinds) != len(set(kinds)):
            problems.append({"item": item.id, "issue": "同一材料种类出现多条用量"})
        for usage in item.usages:
            if usage.quantity <= 0:
                problems.append({"item": item.id, "material": usage.material.id, "issue": "用量不为正"})
            if usage.material.id not in materials:
                problems.append({"item": item.id, "material": usage.material.id, "issue": "用量引用了未登记的材料"})
        parts = {part.id: part for part in item.parts}
        for part in item.parts:
            if part.material_id not in materials:
                problems.append({"item": item.id, "part": part.id, "issue": "模块引用了未登记的材料"})
            if part.max_side_mm - 1e-6 > item.module_max_mm:
                problems.append(
                    {"item": item.id, "part": part.id, "issue": "模块超过模块上限", "max_side_mm": round(part.max_side_mm, 1)}
                )
        for hole in item.holes:
            part = parts.get(hole.part_id)
            if part is None:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔引用了不存在的模块"})
                continue
            if hole_edge_distance(hole, part) < -1e-9:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出所属模块"})
        if item.frame_length_m <= 0:
            problems.append({"item": item.id, "issue": "没有铝型材框架"})
        if item.connector_count <= 0:
            problems.append({"item": item.id, "issue": "没有连接件"})
        if item.self_weight_kg <= 0:
            problems.append({"item": item.id, "issue": "自重不为正"})
        if item.total_weight_kg + 1e-9 < item.self_weight_kg:
            problems.append({"item": item.id, "issue": "总重小于自重"})
        if item.ballast_kg < 0:
            problems.append({"item": item.id, "issue": "配重为负"})
        if item.structure == "lightbox" and item.led_count <= 0:
            problems.append({"item": item.id, "issue": "灯箱没有 LED 模组"})
        if item.structure == "platform":
            if item.beam_span_mm <= 0 or item.beam_spacing_mm <= 0:
                problems.append({"item": item.id, "issue": "地台缺少横梁参数"})
            elif item.deflection_mm <= 0:
                problems.append({"item": item.id, "issue": "地台挠度不为正"})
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
        f"{len(items)} 种单件的模块、开孔与用料自洽",
        measured={
            "items": len(items),
            "parts": sum(len(item.parts) for item in items),
            "holes": sum(len(item.holes) for item in items),
            "usages": sum(len(item.usages) for item in items),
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
                problems.append({"part": placement.part_id, "issue": "排版中出现未知模块"})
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
        f"{len(expected)} 块下料模块全部排入 {len(result.sheets)} 张板",
        measured={"expected": len(expected), "placed": len(placed), "sheets": len(result.sheets)},
    )


def check_material_accounting(quote: Mapping[str, Any], items: Sequence[Item], nesting: Mapping[str, Any]) -> Check:
    problems: list[dict[str, Any]] = []
    sheet_counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        sheet_counts[sheet["material_id"]] = sheet_counts.get(sheet["material_id"], 0) + 1
    measured: dict[str, float] = {}
    for item in items:
        for usage in item.usages:
            measured[usage.material.id] = measured.get(usage.material.id, 0.0) + usage.quantity * item.quantity
    quoted = {row["material_id"]: row for row in quote["materials"]}
    for material_id, count in sheet_counts.items():
        row = quoted.get(material_id)
        if row is None:
            problems.append({"material": material_id, "issue": "排版用到但报价未列出"})
        elif row.get("sheets") != count:
            problems.append(
                {"material": material_id, "issue": "整板张数与排版不一致", "quoted": row.get("sheets"), "nested": count}
            )
    for material_id, quantity in sorted(measured.items()):
        row = quoted.get(material_id)
        if row is None:
            problems.append({"material": material_id, "issue": "有用量但报价未列出"})
        elif _dec(row["quantity"]) + _dec("0.001") < _dec(quantity):
            problems.append(
                {
                    "material": material_id,
                    "issue": "报价用料少于实际用量",
                    "quoted": row["quantity"],
                    "measured": round(quantity, 4),
                }
            )
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"materials": len(measured), "sheets": sum(sheet_counts.values())},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "整板张数与排版一致，报价用料覆盖实际用量",
        measured={"materials": len(measured), "sheets": sum(sheet_counts.values())},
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
