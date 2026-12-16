"""展陈/展台排版：把木结构板与亚克力模块排到 2440×1220 标准板上（复用 core 排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import SHEET_KINDS, Item

NESTING_CONTRACT = "nesting.exhibition@1.0.0"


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


def sheet_sizes(items: Sequence[Item]) -> dict[str, tuple[float, float]]:
    sheets: dict[str, tuple[float, float]] = {}
    for item in items:
        for material in item.materials.values():
            if material.kind in SHEET_KINDS:
                sheets[material.id] = (material.sheet_length, material.sheet_width)
    return sheets


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    return nest_rectangles(_rows(items), sheet_sizes(items), kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names = {
        material.id: f"{material.name}（{material.thickness:g} mm）"
        for item in items
        for material in item.materials.values()
        if material.kind in SHEET_KINDS
    }
    return contract_dict(result, rows, names, NESTING_CONTRACT)
