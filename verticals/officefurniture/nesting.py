"""办公家具排版：把板材/钢板下料部件排到 2440×1220 标准板（复用 core 的断头锯排版器）。

布面板与铝型材不占用标准板：布艺按面积、型材按米计价，进不了板材排版。
"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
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
    return contract_dict(result, rows, names, NESTING_CONTRACT)
