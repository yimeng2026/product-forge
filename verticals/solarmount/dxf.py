"""光伏支架单件 DXF：连接板/底板/棚顶轮廓用 CUT，螺栓孔用 HOLES，LABEL 标编号与规格。

型钢件（立柱、横梁、斜撑、回转轴）不出 DXF，进切割清单按长度下料。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"

PART_GAP = 120.0


def plate_layout(item: Item, gap: float = PART_GAP) -> tuple[list[tuple[Part, float, float]], float, float]:
    placed: list[tuple[Part, float, float]] = []
    x = 0.0
    height = 0.0
    for part in item.plate_parts:
        placed.append((part, x, 0.0))
        x += part.length + gap
        height = max(height, part.width)
    total_width = x - gap if placed else 0.0
    return placed, total_width, height


def render_item_dxf(item: Item) -> str:
    placed, width, height = plate_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge solarmount | {item.id} {item.name} | {item.material.kind} t={item.material.thickness:g} | "
            f"{len(item.plate_parts)} plate parts | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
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
        for hole in part.holes:
            document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        document.add(
            text(
                LAYER_LABEL,
                (dx + 6, dy + part.width - 14),
                f"{part.key} {part.length:g}x{part.width:g}x{part.thickness:g} x{part.quantity}",
                7,
            ),
            LAYER_LABEL,
        )
        document.add(
            text(
                LAYER_LABEL,
                (dx + 6, dy + 6),
                f"{part.id} {part.role} M{item.bolt_diameter:g}" if part.holes else f"{part.id} {part.role}",
                5,
            ),
            LAYER_LABEL,
        )

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"{item.material.kind} t{item.material.thickness:g} {item.material.finish} plates {len(item.plate_parts)} bolts {item.bolt_count}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
