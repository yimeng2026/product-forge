"""铝型材/门窗排版：只把玻璃与窗台板等板材件排到标准板材（复用 core 排版器）。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.fab.nesting import NestItem, nest as nest_rectangles
from core.fab.nesting import to_dict as rects_to_dict
from core.geometry import NestResult

from .model import GlassMaterial, Item, PanelMaterial

NESTING_CONTRACT = "nesting.aluminum@1.0.0"


def _rows(items: Sequence[Item]) -> list[NestItem]:
    rows: list[NestItem] = []
    for item in items:
        for pane in item.panes:
            for instance in range(1, item.quantity + 1):
                rows.append(
                    NestItem(
                        part_id=pane.id,
                        instance=instance,
                        length=pane.width,
                        width=pane.height,
                        material=pane.material_id,
                        name=f"{item.name}·{pane.role}",
                    )
                )
        for panel in item.panels:
            for instance in range(1, item.quantity + 1):
                rows.append(
                    NestItem(
                        part_id=panel.id,
                        instance=instance,
                        length=panel.length,
                        width=panel.width,
                        material=panel.material_id,
                        name=f"{item.name}·{panel.role}",
                    )
                )
    return rows


def _sheets(items: Sequence[Item]) -> dict[str, tuple[float, float]]:
    sheets: dict[str, tuple[float, float]] = {}
    for item in items:
        if isinstance(item.glass, GlassMaterial):
            sheets[item.glass.id] = (item.glass.sheet_length, item.glass.sheet_width)
        if isinstance(item.panel, PanelMaterial):
            sheets[item.panel.id] = (item.panel.sheet_length, item.panel.sheet_width)
    return sheets


def nest_items(items: Sequence[Item], *, spacing: float, trim: float) -> NestResult:
    return nest_rectangles(_rows(items), _sheets(items), kerf=spacing, trim=trim)


def nesting_to_dict(result: NestResult, items: Sequence[Item]) -> dict[str, Any]:
    names: dict[str, str] = {}
    for item in items:
        if isinstance(item.glass, GlassMaterial):
            names[item.glass.id] = f"{item.glass.name}（{item.glass.build}）"
        if isinstance(item.panel, PanelMaterial):
            names[item.panel.id] = f"{item.panel.name}（{item.panel.thickness:g} mm）"
    data = rects_to_dict(result, _rows(items), names, contract=NESTING_CONTRACT)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": NESTING_CONTRACT, **data}


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts
