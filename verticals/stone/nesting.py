"""石材/玻璃排版：单件矩形排到标准板材（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
from core.geometry import NestResult

from .model import Piece

NESTING_CONTRACT = "nesting.stone@1.0.0"


def nest_pieces(pieces: Sequence[Piece], *, spacing: float, trim: float) -> NestResult:
    items = [
        NestItem(part_id=piece.id, instance=index, length=piece.width, width=piece.height, material=piece.material.id, name=piece.name)
        for piece in pieces
        for index in range(1, piece.quantity + 1)
    ]
    sheets = {piece.material.id: (piece.material.sheet_length, piece.material.sheet_width) for piece in pieces}
    return nest_rectangles(items, sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, pieces: Sequence[Piece]) -> dict[str, Any]:
    items = [
        NestItem(part_id=piece.id, instance=index, length=piece.width, width=piece.height, material=piece.material.id, name=piece.name)
        for piece in pieces
        for index in range(1, piece.quantity + 1)
    ]
    material_names = {piece.material.id: f"{piece.material.name}（{piece.material.thickness:g} mm）" for piece in pieces}
    data = rects_to_dict(result, items, material_names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
