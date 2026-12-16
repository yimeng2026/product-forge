"""石材/玻璃垂直的不变量：单件几何自洽、排版完整、用料与成本守恒。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from core.checks import nesting_complete, sheet_accounting_problems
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
    by_id = {piece.id: piece for piece in pieces}
    return nesting_complete(
        result,
        expected,
        by_id,
        lambda piece: (piece.width, piece.height),
        key="piece",
        unknown_issue="排版中出现未知单件",
        size_issue="排版尺寸与单件尺寸不一致",
        unit="件",
        sheet_unit="张板",
    )


def check_material_accounting(quote: Mapping[str, Any], pieces: Sequence[Piece], nesting: Mapping[str, Any]) -> Check:
    problems = sheet_accounting_problems(quote, nesting)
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
