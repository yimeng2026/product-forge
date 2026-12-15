"""电气成套/配电柜单件 DXF：图层 CUT / BEND / HOLES / LABEL。

柜体板件按一排展开；折弯线画在折边内侧 20 mm 处，门装元件的开孔画在 CUT 层，
安装孔、铰链孔与接地孔画在 HOLES 层。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, line, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_BEND = "BEND"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"

PART_GAP = 60.0
BEND_INSET = 20.0
CUTOUT_CLEARANCE = 4.0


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


def cutout_rects(item: Item) -> list[tuple[float, float, float, float]]:
    return [
        (
            component.x - CUTOUT_CLEARANCE,
            component.y - CUTOUT_CLEARANCE,
            component.x + component.width + CUTOUT_CLEARANCE,
            component.y + component.height + CUTOUT_CLEARANCE,
        )
        for component in item.components
        if component.mounted_on == "door"
    ]


def bend_segments(part: Part, dx: float, dy: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    segments = []
    for side in part.bend_sides:
        if side == "left":
            segments.append(((dx + BEND_INSET, dy + BEND_INSET), (dx + BEND_INSET, dy + part.width - BEND_INSET)))
        elif side == "right":
            segments.append(((dx + part.length - BEND_INSET, dy + BEND_INSET), (dx + part.length - BEND_INSET, dy + part.width - BEND_INSET)))
        elif side == "bottom":
            segments.append(((dx + BEND_INSET, dy + BEND_INSET), (dx + part.length - BEND_INSET, dy + BEND_INSET)))
        else:
            segments.append(
                ((dx + BEND_INSET, dy + part.width - BEND_INSET), (dx + part.length - BEND_INSET, dy + part.width - BEND_INSET))
            )
    return segments


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge switchgear | {item.id} {item.name} | {item.material.kind} t={item.thickness:g} | "
            f"{item.ip_rating} | {len(item.parts)} parts | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_BEND, 5)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    for part, dx, dy in placed:
        document.add(
            polyline(LAYER_CUT, [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)]),
            LAYER_CUT,
        )
        for start, end in bend_segments(part, dx, dy):
            document.add(line(LAYER_BEND, start, end), LAYER_BEND)
        for hole in item.holes:
            if hole.part_id == part.id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        document.add(text(LAYER_LABEL, (dx + 6, dy + part.width - 14), f"{part.key} {part.length:g}x{part.width:g}", 7), LAYER_LABEL)

    door = item.part("front_door")
    if door is not None:
        rects = cutout_rects(item)
        dx = next(x for part, x, _ in placed if part.id == door.id)
        for x0, y0, x1, y1 in rects:
            document.add(
                polyline(
                    LAYER_CUT,
                    [(dx + x0, y0), (dx + x1, y0), (dx + x1, y1), (dx + x0, y1)],
                ),
                LAYER_CUT,
            )
        for component in item.components:
            if component.mounted_on == "door":
                document.add(
                    text(LAYER_LABEL, (dx + component.x + 4, component.y + component.height - 12), component.kind, 6),
                    LAYER_LABEL,
                )

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name} {item.ip_rating}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"{item.material.kind} t{item.thickness:g} {item.finish} bus {item.busbar.area_mm2:g}mm2 parts {len(item.parts)}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
