"""钣金零件示意图与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Any, Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .model import Part

PART_LIMIT = 6
THUMBNAIL_WIDTH = 320
NOTE = "示意图，非渲染效果图"


def render_flat_pattern(part: Part, *, width_px: int = 900) -> bytes:
    margin = 70
    scale = (width_px - 2 * margin) / max(part.flat_width, 1.0)
    height_px = int(part.flat_height * scale) + 2 * margin + 60
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 40)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (part.flat_height - y) * scale)

    corners = [point(0, 0), point(part.flat_width, 0), point(part.flat_width, part.flat_height), point(0, part.flat_height)]
    draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)

    for bend in part.bends:
        if bend.axis == "x":
            start, end = point(bend.line_offset, 0), point(bend.line_offset, part.flat_height)
        else:
            start, end = point(0, bend.line_offset), point(part.flat_width, bend.line_offset)
        _dashed(draw, start, end, fill=(220, 38, 38))

    for hole in part.holes:
        if hole.shape == "round":
            radius = float(hole.diameter or 0.0) / 2.0 * scale
            cx, cy = point(hole.flat_x, hole.flat_y)
            draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 255, 255), outline=(22, 163, 74), width=2)
        else:
            length = float(hole.length or 0.0) / 2.0 * scale
            slot_width = float(hole.width or 0.0) / 2.0 * scale
            cx, cy = point(hole.flat_x, hole.flat_y)
            draw.rectangle([cx - length, cy - slot_width, cx + length, cy + slot_width], fill=(255, 255, 255), outline=(22, 163, 74), width=2)

    draw.text((margin, 12), f"{part.id} {part.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{part.material.grade} t{part.thickness:g}　展开 {part.flat_width:.1f}×{part.flat_height:.1f} mm",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text((margin, height_px - 28), NOTE, fill=(107, 114, 128), font=font(15))
    return png_bytes(image)


def _dashed(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float], *, fill: tuple[int, int, int]) -> None:
    length = max(abs(end[0] - start[0]), abs(end[1] - start[1]))
    steps = max(1, int(length // 14))
    for index in range(steps):
        if index % 2:
            continue
        t0, t1 = index / steps, min(1.0, (index + 1) / steps)
        draw.line(
            [
                (start[0] + (end[0] - start[0]) * t0, start[1] + (end[1] - start[1]) * t0),
                (start[0] + (end[0] - start[0]) * t1, start[1] + (end[1] - start[1]) * t1),
            ],
            fill=fill,
            width=2,
        )


def render_part_overview(parts: Sequence[Part], *, limit: int = PART_LIMIT) -> bytes:
    tiles = [(render_flat_pattern(part, width_px=760), f"{part.id} {part.name}") for part in parts[:limit]]
    return grid_image(tiles, columns=2, cell_width=620)


def render_thumbnail(design: Mapping[str, Any], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import SheetMetalProcessEngine

    parts = SheetMetalProcessEngine().process(design)
    image = Image.open(io.BytesIO(render_flat_pattern(parts[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text((14, image.height - 46), f"{parts[0].category}　{len(parts)} 种零件", fill=(71, 85, 105), font=font(18))
    return shrink(png_bytes(image), width=width)
