"""金属吊顶/墙面单件 DXF：图层 CUT / BEND / HOLES / LABEL。"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_BEND = "BEND"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"


def render_item_dxf(item: Item) -> str:
    width, height = item.flat_width, item.flat_height
    document = DxfDocument(
        comment=(
            f"product-forge metalceiling | {item.id} {item.name} | {item.material.kind} t={item.thickness:g} | "
            f"flat {width:.1f}x{height:.1f} mm | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_BEND, 1)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    document.add(polyline(LAYER_CUT, [(0, 0), (width, 0), (width, height), (0, height)]), LAYER_CUT)

    for bend in item.bends:
        if bend.axis == "x":
            points = [(bend.line_offset, 0), (bend.line_offset, height)]
        else:
            points = [(0, bend.line_offset), (width, bend.line_offset)]
        document.add(polyline(LAYER_BEND, points, closed=False), LAYER_BEND)
        if bend.axis == "x":
            label_at = (bend.line_offset + 6, 10)
        else:
            label_at = (6, bend.line_offset + 6)
        document.add(text(LAYER_LABEL, label_at, f"BEND {bend.edge} {bend.height:g}", 6), LAYER_LABEL)

    for hole in item.holes:
        document.add(circle(LAYER_HOLES, (hole.x + item.offset_x, hole.y + item.offset_y), hole.radius), LAYER_HOLES)

    document.add(text(LAYER_LABEL, (6, height - 12), f"{item.id} {item.name}", 10), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, height - 28),
            f"{item.material.kind} t{item.thickness:g} {item.coating} flat {width:.1f}x{height:.1f} holes {len(item.holes)}",
            6,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
