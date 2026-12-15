"""标识/亚克力单件示意图与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .model import Item

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
ITEM_LIMIT = 6


def render_plan(item: Item, *, width_px: int = 900) -> bytes:
    margin = 80
    scale = (width_px - 2 * margin) / max(item.flat_width, 1.0)
    height_px = int(item.flat_height * scale) + 2 * margin + 60
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 40)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (item.flat_height - y) * scale)

    corners = [point(0, 0), point(item.flat_width, 0), point(item.flat_width, item.flat_height), point(0, item.flat_height)]
    draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)

    x0, y0, x1, y1 = item.main_face
    if item.engrave_length > 0:
        corners = [point(x0 + 10, y0 + 10), point(x1 - 10, y0 + 10), point(x1 - 10, y1 - 10), point(x0 + 10, y1 - 10)]
        draw.line(corners + [corners[0]], fill=(79, 70, 229), width=2)
        draw.text(point(x0 + 14, y1 - 32), "ENGRAVE", fill=(79, 70, 229), font=font(15))

    if item.led is not None and item.led.count > 0:
        cy = (y0 + y1) / 2
        draw.line([point(x0 + 12, cy - item.led.width / 2), point(x1 - 12, cy - item.led.width / 2)], fill=(245, 158, 11), width=3)
        draw.line([point(x0 + 12, cy + item.led.width / 2), point(x1 - 12, cy + item.led.width / 2)], fill=(245, 158, 11), width=3)
        draw.text(point(x0 + 14, cy + item.led.width), f"LED×{item.led.count}", fill=(180, 83, 9), font=font(15))

    for hole in item.holes:
        radius = hole.radius * scale
        cx, cy = point(hole.flat_x, hole.flat_y)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(22, 163, 74), width=3)

    for bend in item.bends:
        if bend.axis == "x":
            start, end = point(bend.line_offset, 0), point(bend.line_offset, item.flat_height)
        else:
            start, end = point(0, bend.line_offset), point(item.flat_width, bend.line_offset)
        draw.line([start, end], fill=(220, 38, 38), width=2)

    draw.text((margin, 12), f"{item.id} {item.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{item.material.kind} {item.material.thickness:g} mm　展开 {item.flat_width:.0f}×{item.flat_height:.0f} mm",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text((margin, height_px - 28), NOTE, fill=(107, 114, 128), font=font(15))
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_plan(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=2, cell_width=620)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import SignageProcessEngine

    items = SignageProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text((14, image.height - 46), f"{items[0].category}　{len(items)} 种单件", fill=(71, 85, 105), font=font(18))
    return shrink(png_bytes(image), width=width)
