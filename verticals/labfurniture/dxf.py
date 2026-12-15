"""实验室家具单件 DXF：图层 CUT / EDGE / HOLES / LABEL。

台面与柜体部件按一排展开；台面上的水槽开孔画在 CUT 层，水电孔与五金孔画在 HOLES 层，
封边边画在 EDGE 层。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_EDGE = "EDGE"
LAYER_HOLES = "HOLES"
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


def sink_rect(item: Item) -> tuple[float, float, float, float] | None:
    if item.sink is None:
        return None
    x0 = (item.width - item.sink.width) / 2.0
    y0 = (item.depth - item.sink.height) / 2.0
    return (x0, y0, x0 + item.sink.width, y0 + item.sink.height)


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge labfurniture | {item.id} {item.name} | worktop {item.worktop_kind} "
            f"body {item.body_kind} | {len(item.parts)} parts | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_EDGE, 5)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    for part, dx, dy in placed:
        document.add(
            polyline(LAYER_CUT, [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)]),
            LAYER_CUT,
        )
        for side in part.edge_sides:
            if side == "left":
                points = [(dx + EDGE_INSET, dy + EDGE_INSET), (dx + EDGE_INSET, dy + part.width - EDGE_INSET)]
            elif side == "right":
                points = [(dx + part.length - EDGE_INSET, dy + EDGE_INSET), (dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)]
            elif side == "top":
                points = [(dx + EDGE_INSET, dy + part.width - EDGE_INSET), (dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)]
            else:
                points = [(dx + EDGE_INSET, dy + EDGE_INSET), (dx + part.length - EDGE_INSET, dy + EDGE_INSET)]
            document.add(polyline(LAYER_EDGE, points), LAYER_EDGE)
        for hole in item.holes:
            if hole.part_id == part.id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        document.add(text(LAYER_LABEL, (dx + 6, dy + part.width - 14), f"{part.key} {part.length:g}x{part.width:g}", 7), LAYER_LABEL)

    worktop = item.part("worktop")
    rect = sink_rect(item)
    if worktop is not None and rect is not None:
        dx = next(x for part, x, _ in placed if part.id == worktop.id)
        document.add(
            polyline(LAYER_CUT, [(dx + rect[0], rect[1]), (dx + rect[2], rect[1]), (dx + rect[2], rect[3]), (dx + rect[0], rect[3])]),
            LAYER_CUT,
        )
        document.add(text(LAYER_LABEL, (dx + rect[0] + 6, rect[1] + 8), "SINK", 6), LAYER_LABEL)

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"top {item.worktop_kind} {item.worktop_thickness:g} body {item.body_kind} {item.body_thickness:g} parts {len(item.parts)}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
