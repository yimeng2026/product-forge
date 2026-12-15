"""标识/亚克力单件 DXF：图层 CUT / ENGRAVE / HOLES / LABEL。"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_ENGRAVE = "ENGRAVE"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"


def render_item_dxf(item: Item) -> str:
    width, height = item.flat_width, item.flat_height
    x0, y0, x1, y1 = item.main_face
    document = DxfDocument(
        comment=(
            f"product-forge signage | {item.id} {item.name} | {item.material.kind} t={item.material.thickness:g} | "
            f"flat {width:.1f}x{height:.1f} mm | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_ENGRAVE, 4)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    document.add(polyline(LAYER_CUT, [(0, 0), (width, 0), (width, height), (0, height)]), LAYER_CUT)

    if item.engrave_length > 0:
        inset = 10.0
        if x1 - x0 > 3 * inset and y1 - y0 > 3 * inset:
            document.add(
                polyline(
                    LAYER_ENGRAVE,
                    [(x0 + inset, y0 + inset), (x1 - inset, y0 + inset), (x1 - inset, y1 - inset), (x0 + inset, y1 - inset)],
                ),
                LAYER_ENGRAVE,
            )

    if item.led is not None and item.led.count > 0 and x1 - x0 > 40:
        channel_y = (y0 + y1) / 2 - item.led.width / 2
        document.add(
            polyline(
                LAYER_ENGRAVE,
                [(x0 + 12, channel_y), (x1 - 12, channel_y), (x1 - 12, channel_y + item.led.width), (x0 + 12, channel_y + item.led.width)],
            ),
            LAYER_ENGRAVE,
        )

    for hole in item.holes:
        document.add(circle(LAYER_HOLES, (hole.flat_x, hole.flat_y), hole.radius), LAYER_HOLES)

    label_y = height - 12
    document.add(text(LAYER_LABEL, (6, label_y), f"{item.id} {item.name}", 9), LAYER_LABEL)
    document.add(
        text(LAYER_LABEL, (6, label_y - 16), f"{item.material.kind} t{item.material.thickness:g} flat {width:.1f}x{height:.1f}", 7),
        LAYER_LABEL,
    )
    if item.text_height > 0:
        document.add(text(LAYER_LABEL, (6, label_y - 30), f"text h{item.text_height:g} stroke {item.stroke_width:g}", 6), LAYER_LABEL)
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
