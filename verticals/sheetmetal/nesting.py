"""钣金排版：把展开件排到标准板材上（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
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
    data = rects_to_dict(result, items, material_names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    data.pop("contract", None)
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
