"""铝型材/门窗的不变量：切割/玻璃/五金自洽、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Item, Panel, Pane, hole_edge_distance, mitered_frame_count, required_corner_cleats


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
        if not item.profile_cuts:
            problems.append({"item": item.id, "issue": "没有型材切割行"})
        if item.glass is not None and not item.panes:
            problems.append({"item": item.id, "issue": "有玻璃材料但没有玻璃件"})
        if item.category == "sill_board" and not item.panels:
            problems.append({"item": item.id, "issue": "窗台板没有板材件"})
        if abs(sum(cut.total_length_m for cut in item.profile_cuts) - item.profile_length_m) > 1e-9:
            problems.append({"item": item.id, "issue": "型材总米数与切割行不一致"})
        if abs(sum(cut.weight_kg for cut in item.profile_cuts) - item.profile_weight_kg) > 1e-9:
            problems.append({"item": item.id, "issue": "型材总重量与切割行不一致"})
        if abs(sum(pane.area_m2 * pane.quantity for pane in item.panes) - item.glass_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "玻璃面积与玻璃件不一致"})
        if abs(sum(panel.area_m2 * panel.quantity for panel in item.panels) - item.panel_area_m2) > 1e-9:
            problems.append({"item": item.id, "issue": "窗台板面积与板材件不一致"})
        for cut in item.profile_cuts:
            if cut.length <= 0 or cut.quantity < 1:
                problems.append({"item": item.id, "cut": cut.id, "issue": "切割长度或数量不为正"})
            if cut.angle not in (45, 90):
                problems.append({"item": item.id, "cut": cut.id, "issue": "切割角度不是 45/90", "angle": cut.angle})
        expected_cleats = required_corner_cleats(item.category, item.sash_count)
        if item.required_corner_cleats != expected_cleats:
            problems.append(
                {"item": item.id, "issue": "组角角码需求与扇数不一致", "expected": expected_cleats, "actual": item.required_corner_cleats}
            )
        if item.mitered_frames != mitered_frame_count(item.category, item.sash_count):
            problems.append({"item": item.id, "issue": "45° 框数与扇数不一致"})
        if item.drain_units > 0 and len([hole for hole in item.holes if hole.kind == "drain"]) != item.drain_units * item.drain_holes_per_unit:
            problems.append({"item": item.id, "issue": "排水孔数量与每扇孔数不一致"})
        panes = {pane.id: pane for pane in item.panes}
        for hole in item.holes:
            pane = panes.get(hole.part_id)
            if pane is None:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔引用了不存在的玻璃件"})
                continue
            if hole_edge_distance(hole, pane.width, pane.height) < -1e-9:
                problems.append({"item": item.id, "hole": hole.id, "issue": "孔超出所属玻璃件"})
        for row in item.hardware:
            if row.quantity < 1:
                problems.append({"item": item.id, "hardware": row.id, "issue": "五金数量小于 1"})
        expected_weight = item.profile_weight_kg + item.glass_weight_kg + item.panel_weight_kg
        if abs(item.weight_kg - expected_weight) > 1e-9:
            problems.append({"item": item.id, "issue": "总重与型材/玻璃/板材重量之和不一致"})
        if item.glass is not None and item.required_glass_thickness <= 0:
            problems.append({"item": item.id, "issue": "玻璃最小厚度未计算"})
        if item.wind_pressure_kpa <= 0:
            problems.append({"item": item.id, "issue": "设计风压不为正"})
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
        f"{len(items)} 种单件的型材切割、玻璃、板材与五金自洽",
        measured={
            "items": len(items),
            "cuts": sum(item.cut_count for item in items),
            "panes": sum(item.pane_count for item in items),
            "hardware": sum(item.hardware_count for item in items),
            "holes": sum(len(item.holes) for item in items),
        },
    )


def check_nesting_complete(result: NestResult, items: Sequence[Item]) -> Check:
    expected = {
        (part.id, instance)
        for item in items
        for part in (*item.panes, *item.panels)
        for instance in range(1, item.quantity + 1)
    }
    placed: set[tuple[str, int]] = set()
    by_part = {part.id: part for item in items for part in (*item.panes, *item.panels)}
    problems: list[dict[str, Any]] = []
    for layout in result.sheets:
        for placement in layout.placements:
            key = (placement.part_id, placement.instance)
            if key in placed:
                problems.append({"part": placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(key)
            part = by_part.get(placement.part_id)
            if part is None:
                problems.append({"part": placement.part_id, "issue": "排版中出现未知板材件"})
                continue
            sizes = sorted([placement.length, placement.width])
            if isinstance(part, Pane):
                expected_sizes = sorted([part.width, part.height])
            elif isinstance(part, Panel):
                expected_sizes = sorted([part.length, part.width])
            else:
                problems.append({"part": part.id, "issue": "未知板材件类型"})
                continue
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
        f"{len(expected)} 块玻璃/窗台板全部排入 {len(result.sheets)} 张板",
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
    parts_weight = sum(_dec(item.glass_weight_kg + item.panel_weight_kg) * item.quantity for item in items)
    if material_weight + _dec("0.0001") < parts_weight:
        problems.append({"issue": "材料重量小于玻璃与窗台板重量"})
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
        "板材张数与排版一致，材料重量覆盖玻璃与窗台板重量",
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
