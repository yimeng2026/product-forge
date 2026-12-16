"""跨垂直共用的不变量检查：报价守恒、排版完整性、板材张数对账。

判定口径、阈值与检查 id 与各垂直原有实现保持一致；垂直之间只在取值方式与文案上不同，
由调用方通过回调与参数提供，这里不替垂直做取舍。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.fab.nesting import sheet_counts
from core.geometry import NestResult


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def cost_conservation(quote: Mapping[str, Any]) -> Check:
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


def nesting_complete(
    result: NestResult,
    expected: set[tuple[str, int]],
    parts: Mapping[str, Any],
    sizes: Callable[[Any], Sequence[float]],
    *,
    key: str = "part",
    unknown_issue: str = "排版中出现未知部件",
    size_issue: str = "排版尺寸与下料尺寸不一致",
    unit: str = "块下料板件",
    sheet_unit: str = "张板",
) -> Check:
    placed: set[tuple[str, int]] = set()
    problems: list[dict[str, Any]] = []
    for layout in result.sheets:
        for placement in layout.placements:
            identity = (placement.part_id, placement.instance)
            if identity in placed:
                problems.append({key: placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(identity)
            part = parts.get(placement.part_id)
            if part is None:
                problems.append({key: placement.part_id, "issue": unknown_issue})
                continue
            placed_sizes = sorted([placement.length, placement.width])
            expected_sizes = sorted(sizes(part))
            if any(abs(a - b) > 1e-6 for a, b in zip(placed_sizes, expected_sizes)):
                problems.append({key: part.id, "issue": size_issue})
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
        f"{len(expected)} {unit}全部排入 {len(result.sheets)} {sheet_unit}",
        measured={"expected": len(expected), "placed": len(placed), "sheets": len(result.sheets)},
    )


def sheet_accounting_problems(
    quote: Mapping[str, Any],
    nesting: Mapping[str, Any],
    *,
    sheet_issue: str = "板材张数与排版不一致",
) -> list[dict[str, Any]]:
    """核对报价里的板材张数与排版是否一致，返回问题列表。"""
    problems: list[dict[str, Any]] = []
    counts = sheet_counts(nesting)
    quoted = {row["material_id"]: row for row in quote["materials"]}
    for material_id, count in counts.items():
        row = quoted.get(material_id)
        if row is None:
            problems.append({"material": material_id, "issue": "排版用到但报价未列出"})
        elif row["sheets"] != count:
            problems.append({"material": material_id, "issue": sheet_issue, "quoted": row["sheets"], "nested": count})
    return problems
