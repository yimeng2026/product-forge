"""酒店家具单件 DXF：图层 CUT / EDGE / HOLES / LABEL。

多材料部件按一排展开：板件、台面、钢件轮廓与洗手盆开孔画在 CUT 层，封边边画在 EDGE 层，
五金孔、盆孔（下水）与管孔画在 HOLES 层，文字标注在 LABEL 层。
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


def edge_points(part: Part, dx: float, dy: float, side: str) -> list[tuple[float, float]]:
    if side == "left":
        return [(dx + EDGE_INSET, dy + EDGE_INSET), (dx + EDGE_INSET, dy + part.width - EDGE_INSET)]
    if side == "right":
        return [(dx + part.length - EDGE_INSET, dy + EDGE_INSET), (dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)]
    if side == "top":
        return [(dx + EDGE_INSET, dy + part.width - EDGE_INSET), (dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)]
    return [(dx + EDGE_INSET, dy + EDGE_INSET), (dx + part.length - EDGE_INSET, dy + EDGE_INSET)]


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge hospitalityfurniture | {item.id} {item.name} | body {item.body.kind} "
            f"door {item.door.kind} veneer {item.veneer.thickness:g} | {len(item.parts)} parts | units: mm"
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
            document.add(polyline(LAYER_EDGE, edge_points(part, dx, dy, side)), LAYER_EDGE)
        for hole in item.holes:
            if hole.part_id == part.id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        label = f"{part.key} {part.length:g}x{part.width:g}"
        document.add(text(LAYER_LABEL, (dx + 6, dy + part.width - 14), label, 7), LAYER_LABEL)

    offsets = {part.id: dx for part, dx, _ in placed}
    for opening in item.openings:
        dx = offsets.get(opening.part_id)
        if dx is None:
            continue
        document.add(
            polyline(
                LAYER_CUT,
                [
                    (dx + opening.x, opening.y),
                    (dx + opening.x + opening.width, opening.y),
                    (dx + opening.x + opening.width, opening.y + opening.height),
                    (dx + opening.x, opening.y + opening.height),
                ],
            ),
            LAYER_CUT,
        )
        document.add(text(LAYER_LABEL, (dx + opening.x + 6, opening.y + 8), "BASIN", 6), LAYER_LABEL)

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"body {item.body.kind} {item.body.thickness:g} door {item.door.kind} {item.door.thickness:g} "
            f"veneer {item.veneer_area_m2:.2f} m2 parts {len(item.parts)}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
