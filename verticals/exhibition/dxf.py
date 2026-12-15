"""展陈/展台单件 DXF：图层只有 CUT / HOLES / LABEL。

面材模块按一排展开；模块轮廓画在 CUT 层，连接孔、散热孔与地台螺栓孔画在 HOLES 层，
模块编号与尺寸画在 LABEL 层。铝型材不进入下料图，只在清单里按米计量。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item, Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"

PART_GAP = 80.0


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


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge exhibition | {item.id} {item.name} | {item.category} | "
            f"module <= {item.module_max_mm:g} mm | {len(item.parts)} parts | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    for part, dx, dy in placed:
        document.add(
            polyline(LAYER_CUT, [(dx, dy), (dx + part.length, dy), (dx + part.length, dy + part.width), (dx, dy + part.width)]),
            LAYER_CUT,
        )
        for hole in item.holes:
            if hole.part_id == part.id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        document.add(text(LAYER_LABEL, (dx + 6, dy + part.width - 14), f"{part.key} {part.length:g}x{part.width:g}", 7), LAYER_LABEL)

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name} {item.connection} {item.frame_series}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, max(height - 28, 6)),
            f"{item.width:.0f}x{item.height:.0f}x{item.depth:.0f} modules {len(item.parts)} holes {len(item.holes)}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
