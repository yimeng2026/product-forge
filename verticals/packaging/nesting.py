"""包装/纸箱排版：展开件排到标准纸板（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.packaging@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    return [
        NestItem(
            part_id=item.id,
            instance=index,
            length=item.blank_width,
            width=item.blank_height,
            material=item.material.id,
            name=item.name,
        )
        for item in items
        for index in range(1, item.quantity + 1)
    ]


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    sheets = {item.material.id: (item.material.sheet_length, item.material.sheet_width) for item in items}
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    names = {item.material.id: item.material.label for item in items}
    return contract_dict(result, _rows(items), names, NESTING_CONTRACT)
