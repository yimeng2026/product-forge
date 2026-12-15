"""光伏支架排版：把连接板、底板与车棚棚顶排到 2440×1220 标准钢板（复用 core 排版器）。

立柱、横梁、斜撑、回转轴是型钢，按切割清单下料，不进钢板排版。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.solarmount@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    rows: list[NestItem] = []
    for item in items:
        for part in item.plate_parts:
            for instance in range(1, item.quantity * part.quantity + 1):
                rows.append(
                    NestItem(
                        part_id=part.id,
                        instance=instance,
                        length=part.length,
                        width=part.width,
                        material=item.material.id,
                        name=f"{item.name}·{part.role}",
                    )
                )
    return rows


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    sheets = {
        item.material.id: (item.material.sheet_length, item.material.sheet_width)
        for item in items
    }
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names = {item.material.id: f"{item.material.name}（{item.material.thickness:g} mm）" for item in items}
    data = rects_to_dict(result, rows, names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
