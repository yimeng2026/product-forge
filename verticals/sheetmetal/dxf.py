"""钣金件 DXF：每个零件一张展开图，图层 CUT / BEND / HOLES / LABEL。"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, line, polyline, text

from .model import Part

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_BEND = "BEND"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"


def render_part_dxf(part: Part) -> str:
    width, height = part.flat_width, part.flat_height
    document = DxfDocument(
        comment=(
            f"product-forge sheetmetal | {part.id} {part.name} | "
            f"{part.material.grade} t={part.thickness:g} | flat {width:.1f}x{height:.1f} mm | units: mm"
        ),
        extent=(width, height),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_BEND, 1)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    document.add(polyline(LAYER_CUT, [(0, 0), (width, 0), (width, height), (0, height)]), LAYER_CUT)

    for bend in part.bends:
        if bend.axis == "x":
            document.add(line(LAYER_BEND, (bend.line_offset, 0), (bend.line_offset, height)), LAYER_BEND)
        else:
            document.add(line(LAYER_BEND, (0, bend.line_offset), (width, bend.line_offset)), LAYER_BEND)

    for hole in part.holes:
        if hole.shape == "round":
            document.add(circle(LAYER_HOLES, (hole.flat_x, hole.flat_y), float(hole.diameter or 0.0) / 2.0), LAYER_HOLES)
        else:
            length = float(hole.length or 0.0)
            slot_width = float(hole.width or 0.0)
            x0 = hole.flat_x - length / 2
            y0 = hole.flat_y - slot_width / 2
            document.add(
                polyline(
                    LAYER_HOLES,
                    [(x0, y0), (x0 + length, y0), (x0 + length, y0 + slot_width), (x0, y0 + slot_width)],
                ),
                LAYER_HOLES,
            )

    label_y = height - 12
    document.add(text(LAYER_LABEL, (6, label_y), f"{part.id} {part.name}", 9), LAYER_LABEL)
    document.add(
        text(LAYER_LABEL, (6, label_y - 16), f"{part.material.grade} t{part.thickness:g} flat {width:.1f}x{height:.1f}", 7),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 6), "UNITS: mm", 5), LAYER_LABEL)
    return document.render()
