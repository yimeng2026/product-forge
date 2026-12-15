"""办公家具单件 DXF：图层 CUT / EDGE / HOLES / LABEL。

板材与钢板部件按一排展开：外轮廓在 CUT 层，封边边在 EDGE 层，32 mm 系统孔、走线孔与
铰链孔在 HOLES 层，尺寸、数量与材料写在 LABEL 层。铝型材按米计，不进板件图。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, line, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_EDGE = "EDGE"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"

PART_GAP = 80.0
EDGE_INSET = 1.2


def plot_parts(item: Item) -> tuple[Part, ...]:
    return tuple(part for part in item.parts if part.kind != "aluminum")


def part_layout(item: Item, gap: float = PART_GAP) -> tuple[list[tuple[Part, float, float]], float, float]:
    placed: list[tuple[Part, float, float]] = []
    x = 0.0
    max_width = 0.0
    for part in plot_parts(item):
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


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge officefurniture | {item.id} {item.name} | {item.category} {item.structure} | "
            f"{item.material.kind} t={item.thickness:g} | parts {len(item.parts)} | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_EDGE, 5)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    for part, dx, dy in placed:
        document.add(
            polyline(
                LAYER_CUT,
                [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)],
            ),
            LAYER_CUT,
        )
        for side in part.edge_band_sides:
            start, end = side_segment(part, side, EDGE_INSET, dx, dy)
            document.add(line(LAYER_EDGE, start, end), LAYER_EDGE)
        for hole in item.holes:
            if hole.part_id == part.id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        document.add(
            text(
                LAYER_LABEL,
                (dx + 6, dy + part.width - 16),
                f"{part.key} {part.length:g}x{part.width:g} x{part.quantity}",
                7,
            ),
            LAYER_LABEL,
        )

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name} {item.category}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"{item.material.kind} t{item.thickness:g} {item.fire_rating} parts {len(item.parts)} "
            f"holes {item.hole_count} edge {item.edge_band_length_mm / 1000.0:.2f}m",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
