"""石材/玻璃垂直的不变量：单件几何自洽、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, Check, failed, passed
from core.geometry import NestResult

from .model import Piece, rect_gap


def _dec(value: Any) -> Decimal:
    return Decimal(str(value))


def check_pieces(pieces: Sequence[Piece], design: Mapping[str, Any]) -> Check:
    problems: list[dict[str, Any]] = []
    seen: set[str] = set()
    for piece in pieces:
        if piece.id in seen:
            problems.append({"piece": piece.id, "issue": "编号重复"})
        seen.add(piece.id)
        if piece.quantity < 1:
            problems.append({"piece": piece.id, "issue": "数量小于 1"})
        lengths = piece.edge_lengths
        for edge in piece.profiled_edges:
            if edge not in lengths:
                problems.append({"piece": piece.id, "issue": f"磨边 {edge} 不存在"})
        for chamfer in piece.chamfers:
            if abs(chamfer.length - lengths.get(chamfer.edge, -1)) > 1e-6:
                problems.append({"piece": piece.id, "chamfer": chamfer.id, "issue": "倒角长度与边不对应"})
            if chamfer.size * 2 > piece.material.thickness + 1e-6:
                problems.append({"piece": piece.id, "chamfer": chamfer.id, "issue": "倒角尺寸超过半个板厚"})
        for label, bounds in piece.opening_rects:
            if bounds[0] < -1e-6 or bounds[1] < -1e-6 or bounds[2] > piece.width + 1e-6 or bounds[3] > piece.height + 1e-6:
                problems.append({"piece": piece.id, "opening": label, "issue": "开孔超出单件范围"})
        rects = piece.opening_rects
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                if rect_gap(rects[i][1], rects[j][1]) <= 0:
                    problems.append({"piece": piece.id, "issue": "开孔重叠"})
        if abs(piece.profiled_length_mm - sum(lengths[edge] for edge in piece.profiled_edges)) > 1e-6:
            problems.append({"piece": piece.id, "issue": "磨边米数与边缘长度不一致"})
        if piece.openings_area_mm2 > piece.width * piece.height + 1e-6:
            problems.append({"piece": piece.id, "issue": "开孔面积超过单件面积"})
    if problems:
        return failed(
            "INV_PIECES",
            KIND_INVARIANT,
            f"{len(problems)} 处单件几何问题",
            measured={"problems": len(problems)},
            details={"issues": problems[:20]},
        )
    return passed(
        "INV_PIECES",
        KIND_INVARIANT,
        f"{len(pieces)} 种单件的尺寸、边缘与开孔自洽",
        measured={"pieces": len(pieces), "openings": sum(len(p.cutouts) + len(p.holes) for p in pieces)},
    )


def check_nesting_complete(result: NestResult, pieces: Sequence[Piece]) -> Check:
    expected = {(piece.id, index) for piece in pieces for index in range(1, piece.quantity + 1)}
    placed: set[tuple[str, int]] = set()
    by_id = {piece.id: piece for piece in pieces}
    problems: list[dict[str, Any]] = []
    for layout in result.sheets:
        for placement in layout.placements:
            key = (placement.part_id, placement.instance)
            if key in placed:
                problems.append({"piece": placement.part_id, "instance": placement.instance, "issue": "重复摆放"})
            placed.add(key)
            piece = by_id.get(placement.part_id)
            if piece is None:
                problems.append({"piece": placement.part_id, "issue": "排版中出现未知单件"})
                continue
            sizes = sorted([placement.length, placement.width])
            expected_sizes = sorted([piece.width, piece.height])
            if any(abs(a - b) > 1e-6 for a, b in zip(sizes, expected_sizes)):
                problems.append({"piece": piece.id, "issue": "排版尺寸与单件尺寸不一致"})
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


def check_material_accounting(quote: Mapping[str, Any], pieces: Sequence[Piece], nesting: Mapping[str, Any]) -> Check:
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
    piece_weight = sum(_dec(piece.weight_kg) * piece.quantity for piece in pieces)
    if material_weight + _dec("0.0001") < piece_weight:
        problems.append({"issue": "材料重量小于单件重量", "material_kg": float(material_weight), "pieces_kg": float(piece_weight)})
    if problems:
        return failed(
            "INV_MATERIAL_ACCOUNTING",
            KIND_INVARIANT,
            f"{len(problems)} 处用料不守恒",
            measured={"material_kg": float(material_weight), "pieces_kg": round(float(piece_weight), 4)},
            details={"issues": problems},
        )
    return passed(
        "INV_MATERIAL_ACCOUNTING",
        KIND_INVARIANT,
        "板材张数与排版一致，材料重量覆盖单件重量",
        measured={"material_kg": float(material_weight), "pieces_kg": round(float(piece_weight), 4)},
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
