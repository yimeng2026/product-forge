"""实验室家具排版：把台面与柜体部件排到标准板材（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.labfurniture@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    return [
        NestItem(
            part_id=part.id,
            instance=index,
            length=part.length,
            width=part.width,
            material=part.material_id,
            name=f"{item.name}·{part.role}",
        )
        for item in items
        for index in range(1, item.quantity + 1)
        for part in item.parts
    ]


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    sheets: dict[str, tuple[float, float]] = {}
    for item in items:
        for material in (item.worktop, item.body):
            if material is not None:
                sheets[material.id] = (material.sheet_length, material.sheet_width)
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names = {}
    for item in items:
        for material in (item.worktop, item.body):
            if material is not None:
                names[material.id] = f"{material.name}（{material.thickness:g} mm）"
    return contract_dict(result, rows, names, NESTING_CONTRACT)
