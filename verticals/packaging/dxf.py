"""包装/纸箱单件 DXF：图层 CUT / CREASE / PRINT / LABEL。"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, line, polyline, text

from .model import Item

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_CREASE = "CREASE"
LAYER_PRINT = "PRINT"
LAYER_LABEL = "LABEL"


def render_item_dxf(item: Item) -> str:
    width, height = item.blank_width, item.blank_height
    document = DxfDocument(
        comment=(
            f"product-forge packaging | {item.id} {item.name} | {item.material.kind} "
            f"{item.material.flute or 'no-flute'} {item.material.grammage:g} g/m2 | "
            f"blank {width:.1f}x{height:.1f} mm | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_CREASE, 1)
    document.add_layer(LAYER_PRINT, 5)
    document.add_layer(LAYER_LABEL, 2)

    document.add(polyline(LAYER_CUT, [(0, 0), (width, 0), (width, height), (0, height)]), LAYER_CUT)

    for crease in item.creases:
        if crease.orientation == "v":
            document.add(line(LAYER_CREASE, (crease.offset, 0), (crease.offset, height)), LAYER_CREASE)
        else:
            document.add(line(LAYER_CREASE, (0, crease.offset), (width, crease.offset)), LAYER_CREASE)

    if item.print_colors > 0 and item.print_area_m2 > 0:
        inset = max(item.bleed, 2.0)
        if width > 3 * inset and height > 3 * inset:
            document.add(
                polyline(
                    LAYER_PRINT,
                    [(inset, inset), (width - inset, inset), (width - inset, height - inset), (inset, height - inset)],
                ),
                LAYER_PRINT,
            )

    label_y = height - 12
    document.add(text(LAYER_LABEL, (6, label_y), f"{item.id} {item.name}", 9), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, label_y - 16),
            f"{item.material.kind} {item.material.flute or '-'} {item.material.grammage:g}g blank {width:.1f}x{height:.1f}",
            7,
        ),
        LAYER_LABEL,
    )
    if item.creases:
        document.add(text(LAYER_LABEL, (6, label_y - 30), f"crease {len(item.creases)} lines w{item.crease_width:g}", 6), LAYER_LABEL)
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
