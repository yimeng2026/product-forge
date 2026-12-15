"""金属吊顶/墙面排版：展开板排到标准板材（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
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
    data = rects_to_dict(result, rows, names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
