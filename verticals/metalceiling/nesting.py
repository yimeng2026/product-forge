"""金属吊顶/墙面排版：展开板排到标准板材（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.metalceiling@1.0.0"


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    rows = [
        NestItem(part_id=item.id, instance=index, length=item.flat_width, width=item.flat_height, material=item.material.id, name=item.name)
        for item in items
        for index in range(1, item.quantity + 1)
    ]
    sheets = {item.material.id: (item.material.sheet_length, item.material.sheet_width) for item in items}
    return nest_rectangles(rows, sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = [
        NestItem(part_id=item.id, instance=index, length=item.flat_width, width=item.flat_height, material=item.material.id, name=item.name)
        for item in items
        for index in range(1, item.quantity + 1)
    ]
    names = {item.material.id: f"{item.material.name}（{item.material.thickness:g} mm）" for item in items}
    return contract_dict(result, rows, names, NESTING_CONTRACT)
