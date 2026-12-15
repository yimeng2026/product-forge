"""医疗家具单件 DXF：图层 CUT / EDGE / HOLES / LABEL。

多材料部件按一排展开：板件与台面轮廓、洗手池池孔画在 CUT 层，封边边画在 EDGE 层，
水电孔、龙头孔、五金孔与通风百叶孔画在 HOLES 层，文字标注在 LABEL 层。
标注只用 ASCII，兼容 R12 读图软件。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, line, polyline, text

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
            f"product-forge medicalfurniture | {item.id} {item.category} | body {item.body.kind} "
            f"t={item.body.thickness:g} | {len(item.parts)} parts | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_EDGE, 5)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    offsets = {part.id: (dx, dy) for part, dx, dy in placed}
    for part, dx, dy in placed:
        document.add(
            polyline(
                LAYER_CUT,
                [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)],
            ),
            LAYER_CUT,
        )
        for side in part.edge_band_sides:
            points = edge_points(part, dx, dy, side)
            document.add(line(LAYER_EDGE, points[0], points[1]), LAYER_EDGE)
        document.add(
            text(LAYER_LABEL, (dx + 6, dy + part.width - 14), f"{part.key} {part.length:g}x{part.width:g} x{part.quantity}", 7),
            LAYER_LABEL,
        )

    for opening in item.openings:
        dx, dy = offsets.get(opening.part_id, (0.0, 0.0))
        document.add(
            polyline(
                LAYER_CUT,
                [
                    (dx + opening.x, dy + opening.y),
                    (dx + opening.x + opening.width, dy + opening.y),
                    (dx + opening.x + opening.width, dy + opening.y + opening.height),
                    (dx + opening.x, dy + opening.y + opening.height),
                ],
            ),
            LAYER_CUT,
        )
        document.add(text(LAYER_LABEL, (dx + opening.x + 6, dy + opening.y + 10), opening.kind.upper(), 6), LAYER_LABEL)

    for hole in item.holes:
        offset = offsets.get(hole.part_id)
        if offset is None:
            continue
        document.add(circle(LAYER_HOLES, (offset[0] + hole.x, offset[1] + hole.y), hole.radius), LAYER_HOLES)

    document.add(
        text(LAYER_LABEL, (6, max(height - 12, 6)), f"{item.id} {item.category} {item.structure}", 10),
        LAYER_LABEL,
    )
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"{item.body.kind} t{item.body.thickness:g} parts {len(item.parts)} holes {len(item.holes)}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
