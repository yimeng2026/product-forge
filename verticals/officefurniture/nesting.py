"""办公家具排版：把板材/钢板下料部件排到 2440×1220 标准板（复用 core 的断头锯排版器）。

布面板与铝型材不占用标准板：布艺按面积、型材按米计价，进不了板材排版。
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.officefurniture@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    rows: list[NestItem] = []
    for item in items:
        for part in item.sheet_parts:
            for set_index in range(1, item.quantity + 1):
                for copy_index in range(1, part.quantity + 1):
                    rows.append(
                        NestItem(
                            part_id=part.id,
                            instance=(set_index - 1) * part.quantity + copy_index,
                            length=part.length,
                            width=part.width,
                            material=part.material_id,
                            name=f"{item.name}·{part.role}",
                        )
                    )
    return rows


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    sheets = {
        material.id: (material.sheet_length, material.sheet_width)
        for item in items
        for material in item.materials
        if material.sheeted
    }
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names = {
        material.id: f"{material.name}（{material.thickness:g} mm）"
        for item in items
        for material in item.materials
        if material.sheeted
    }
    data = rects_to_dict(result, rows, names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
