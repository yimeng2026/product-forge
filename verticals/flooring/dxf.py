"""地板/木饰面单件 DXF：图层 CUT / GROOVE / EDGE / LABEL。

部件按一排展开；拼花品类在板端画出切角线。企口/锁扣槽线画在 GROOVE 层，
封边与倒角边画在 EDGE 层，尺寸与片数写在 LABEL 层。
"""

from __future__ import annotations

import math

from core.fab.dxf import DxfDocument, line, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_GROOVE = "GROOVE"
LAYER_EDGE = "EDGE"
LAYER_LABEL = "LABEL"

PART_GAP = 60.0
EDGE_INSET = 0.8


def part_layout(item: Item, gap: float = PART_GAP) -> tuple[list[tuple[Part, float, float]], float, float]:
    placed: list[tuple[Part, float, float]] = []
    x = 0.0
    max_width = 0.0
    for part in item.parts:
        placed.append((part, x, 0.0))
        x += part.length + gap
        max_width = max(max_width, part.width)
    total_width = x - gap if placed else 0.0
    return placed, total_width, max_width


def side_segment(part: Part, side: str, inset: float, dx: float, dy: float) -> tuple[tuple[float, float], tuple[float, float]]:
    if side == "top":
        return ((dx + inset, dy + part.width - inset), (dx + part.length - inset, dy + part.width - inset))
    if side == "bottom":
        return ((dx + inset, dy + inset), (dx + part.length - inset, dy + inset))
    if side == "left":
        return ((dx + inset, dy + inset), (dx + inset, dy + part.width - inset))
    return ((dx + part.length - inset, dy + inset), (dx + part.length - inset, dy + part.width - inset))


def pattern_cut_segments(
    item: Item, part: Part, dx: float, dy: float
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    if item.pattern not in ("herringbone", "chevron") or part.width <= 0:
        return []
    offset = part.width * math.tan(math.radians(item.pattern_angle)) if item.pattern_angle else part.width
    offset = min(max(offset, 1.0), part.length)
    return [
        ((dx, dy), (dx + offset, dy + part.width)),
        ((dx + part.length, dy), (dx + part.length - offset, dy + part.width)),
    ]


def groove_inset(item: Item) -> float:
    if item.joint == "tongue":
        return max(item.groove_depth, 0.5)
    if item.joint == "click":
        return max(item.click_depth, 0.5)
    return 0.0


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge flooring | {item.id} {item.name} | {item.category} {item.pattern} | "
            f"{item.material.kind} t={item.thickness:g} | {item.pieces} pcs | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_GROOVE, 5)
    document.add_layer(LAYER_EDGE, 3)
    document.add_layer(LAYER_LABEL, 2)

    inset = groove_inset(item)
    for part, dx, dy in placed:
        document.add(
            polyline(
                LAYER_CUT,
                [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)],
            ),
            LAYER_CUT,
        )
        for start, end in pattern_cut_segments(item, part, dx, dy):
            document.add(line(LAYER_CUT, start, end), LAYER_CUT)
        if inset > 0:
            for side in part.groove_sides:
                start, end = side_segment(part, side, inset, dx, dy)
                document.add(line(LAYER_GROOVE, start, end), LAYER_GROOVE)
        for side in part.edge_band_sides:
            start, end = side_segment(part, side, EDGE_INSET, dx, dy)
            document.add(line(LAYER_EDGE, start, end), LAYER_EDGE)
        for side in part.chamfer_sides:
            if side in part.edge_band_sides:
                continue
            start, end = side_segment(part, side, EDGE_INSET * 2.0, dx, dy)
            document.add(line(LAYER_EDGE, start, end), LAYER_EDGE)
        document.add(
            text(
                LAYER_LABEL,
                (dx + 6, dy + part.width - 16),
                f"{part.key} {part.length:g}x{part.width:g} x{part.quantity}",
                7,
            ),
            LAYER_LABEL,
        )

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"{item.material.kind} t{item.thickness:g} {item.surface} {item.pattern} {item.joint} pcs {item.pieces}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
