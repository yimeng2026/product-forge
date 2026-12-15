"""木门/定制门单件 DXF：图层 CUT / EDGE / HOLES / GROOVE / LABEL。

门套有三个下料部件，按一排展开；门板上的玻璃洞与百叶槽分别画在 CUT 与 GROOVE 层。
"""

from __future__ import annotations

from typing import Sequence

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_EDGE = "EDGE"
LAYER_HOLES = "HOLES"
LAYER_GROOVE = "GROOVE"
LAYER_LABEL = "LABEL"

PART_GAP = 60.0
EDGE_INSET = 10.0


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


def glass_rect(item: Item) -> tuple[float, float, float, float] | None:
    if item.glass is None:
        return None
    x0 = (item.width - item.glass.width) / 2.0
    y0 = (item.height - item.glass.height) / 2.0
    return (x0, y0, x0 + item.glass.width, y0 + item.glass.height)


def louver_rects(item: Item) -> list[tuple[float, float, float, float]]:
    if item.louver is None:
        return []
    louver = item.louver
    x0 = (item.width - louver.slot_length) / 2.0
    y0 = (item.height - louver.span_mm) / 2.0
    return [
        (x0, y0 + index * louver.slot_pitch, x0 + louver.slot_length, y0 + index * louver.slot_pitch + louver.slot_width)
        for index in range(louver.slat_count)
    ]


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge wooddoor | {item.id} {item.name} | {item.material.kind} t={item.thickness:g} | "
            f"{len(item.parts)} parts | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_EDGE, 5)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_GROOVE, 4)
    document.add_layer(LAYER_LABEL, 2)

    for part, dx, dy in placed:
        document.add(
            polyline(LAYER_CUT, [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)]),
            LAYER_CUT,
        )
        for edge in item.edges:
            if edge.part_id != part.id:
                continue
            if edge.side == "left":
                points = [(dx + EDGE_INSET, dy + EDGE_INSET), (dx + EDGE_INSET, dy + part.width - EDGE_INSET)]
            elif edge.side == "right":
                points = [(dx + part.length - EDGE_INSET, dy + EDGE_INSET), (dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)]
            elif edge.side == "top":
                points = [(dx + EDGE_INSET, dy + part.width - EDGE_INSET), (dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)]
            else:
                points = [(dx + EDGE_INSET, dy + EDGE_INSET), (dx + part.length - EDGE_INSET, dy + EDGE_INSET)]
            document.add(polyline(LAYER_EDGE, points), LAYER_EDGE)

        for hole in item.holes:
            if hole.part_id == part.id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)

        document.add(text(LAYER_LABEL, (dx + 6, dy + part.width - 14), f"{part.key} {part.length:g}x{part.width:g}", 7), LAYER_LABEL)

    panel = item.parts[0]
    dx, dy = placed[0][1], placed[0][2]
    rect = glass_rect(item)
    if rect is not None:
        document.add(
            polyline(LAYER_CUT, [(dx + rect[0], dy + rect[1]), (dx + rect[2], dy + rect[1]), (dx + rect[2], dy + rect[3]), (dx + rect[0], dy + rect[3])]),
            LAYER_CUT,
        )
    for x0, y0, x1, y1 in louver_rects(item):
        document.add(polyline(LAYER_GROOVE, [(dx + x0, dy + y0), (dx + x1, dy + y0), (dx + x1, dy + y1), (dx + x0, dy + y1)]), LAYER_GROOVE)

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name}", 10), LAYER_LABEL)
    document.add(
        text(LAYER_LABEL, (6, panel.width + 8), f"{item.material.kind} t{item.thickness:g} edge {item.edge_band:g} parts {len(item.parts)}", 7),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
