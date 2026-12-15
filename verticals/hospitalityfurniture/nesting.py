"""酒店家具排版：把多材料下料部件排到各自的标板（复用 core 的断头锯排版器）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
from core.geometry import NestResult

from .model import Item

NESTING_CONTRACT = "nesting.hospitalityfurniture@1.0.0"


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
        for material in item.materials.values():
            sheets[material.id] = (material.sheet_length, material.sheet_width)
    used = {part.material_id for item in items for part in item.parts}
    sheets = {material_id: size for material_id, size in sheets.items() if material_id in used}
    return nest_rectangles(_rows(items), sheets, kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    rows = _rows(items)
    names: dict[str, str] = {}
    for item in items:
        for material in item.materials.values():
            names[material.id] = f"{material.name}（{material.thickness:g} mm）"
    data = rects_to_dict(result, rows, names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
