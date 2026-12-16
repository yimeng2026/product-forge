"""电气成套/配电柜排版：把柜体下料板件排到标准钢板（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.switchgear@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    return [
        NestItem(
            part_id=part.id,
            instance=index,
            length=part.length,
            width=part.width,
            material=item.material.id,
            name=f"{item.name}·{part.role}",
        )
        for item in items
        for index in range(1, item.quantity + 1)
        for part in item.parts
    ]


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    sheets = {item.material.id: (item.material.sheet_length, item.material.sheet_width) for item in items}
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names = {item.material.id: f"{item.material.name}（{item.material.thickness:g} mm）" for item in items}
    return contract_dict(result, rows, names, NESTING_CONTRACT)
