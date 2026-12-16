"""钣金排版：把展开件排到标准板材上（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Sequence

from core.fab.nesting import NestItem, contract_dict
from core.fab.nesting import nest as nest_rectangles
from core.geometry import NestResult

from .model import Part

NESTING_CONTRACT = "nesting.sheetmetal@1.0.0"


def nest_parts(parts: Sequence[Part], *, spacing: float, trim: float) -> NestResult:
    items = [
        NestItem(
            part_id=part.id,
            instance=instance,
            length=part.flat_width,
            width=part.flat_height,
            material=part.material.id,
            name=part.name,
        )
        for part in parts
        for instance in range(1, part.quantity + 1)
    ]
    sheets = {part.material.id: (part.material.sheet_length, part.material.sheet_width) for part in parts}
    return nest_rectangles(items, sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, parts: Sequence[Part]) -> dict[str, Any]:
    items = [
        NestItem(part_id=part.id, instance=instance, length=part.flat_width, width=part.flat_height, material=part.material.id, name=part.name)
        for part in parts
        for instance in range(1, part.quantity + 1)
    ]
    material_names = {part.material.id: f"{part.material.name}（{part.material.grade} {part.material.thickness:g} mm）" for part in parts}
    return contract_dict(result, items, material_names, NESTING_CONTRACT)
