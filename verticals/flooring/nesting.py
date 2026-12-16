"""地板/木饰面排版：把板条部件排到标准板材（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.flooring@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    rows: list[NestItem] = []
    for item in items:
        for part in item.parts:
            for set_index in range(1, item.quantity + 1):
                for copy_index in range(1, part.quantity + 1):
                    rows.append(
                        NestItem(
                            part_id=part.id,
                            instance=(set_index - 1) * part.quantity + copy_index,
                            length=part.length,
                            width=part.width,
                            material=item.material.id,
                            name=f"{item.name}·{part.role}",
                        )
                    )
    return rows


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    sheets = {item.material.id: (item.material.sheet_length, item.material.sheet_width) for item in items}
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names = {item.material.id: item.material.name for item in items}
    return contract_dict(result, rows, names, NESTING_CONTRACT)
