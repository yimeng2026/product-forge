"""木门/定制门示意图与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .dxf import EDGE_INSET, glass_rect, louver_rects, part_layout
from .model import Item

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
ITEM_LIMIT = 6


def render_plan(item: Item, *, width_px: int = 900) -> bytes:
    placed, width, height = part_layout(item)
    margin = 80
    scale = (width_px - 2 * margin) / max(width, 1.0)
    body = int(height * scale)
    height_px = body + 2 * margin + 70
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 50)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (height - y) * scale)

    for part, dx, dy in placed:
        corners = [point(dx, dy), point(dx + part.length, dy), point(dx + part.length, dy + part.width), point(dx, dy + part.width)]
        draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)
        for edge in item.edges:
            if edge.part_id != part.id:
                continue
            if edge.side == "left":
                start, end = point(dx + EDGE_INSET, dy + EDGE_INSET), point(dx + EDGE_INSET, dy + part.width - EDGE_INSET)
            elif edge.side == "right":
                start, end = point(dx + part.length - EDGE_INSET, dy + EDGE_INSET), point(dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)
            elif edge.side == "top":
                start, end = point(dx + EDGE_INSET, dy + part.width - EDGE_INSET), point(dx + part.length - EDGE_INSET, dy + part.width - EDGE_INSET)
            else:
                start, end = point(dx + EDGE_INSET, dy + EDGE_INSET), point(dx + part.length - EDGE_INSET, dy + EDGE_INSET)
            draw.line([start, end], fill=(37, 99, 235), width=2)
        draw.text(point(dx + 8, dy + part.width - 30), part.key, fill=(71, 85, 105), font=font(14))

    dx, dy = placed[0][1], placed[0][2]
    rect = glass_rect(item)
    if rect is not None:
        corners = [point(dx + rect[0], dy + rect[1]), point(dx + rect[2], dy + rect[1]), point(dx + rect[2], dy + rect[3]), point(dx + rect[0], dy + rect[3])]
        draw.line(corners + [corners[0]], fill=(14, 165, 233), width=3)
        draw.text(point(dx + rect[0] + 8, dy + rect[3] - 24), f"GLASS {item.glass.thickness:g}", fill=(3, 105, 161), font=font(15))
    for x0, y0, x1, y1 in louver_rects(item):
        corners = [point(dx + x0, dy + y0), point(dx + x1, dy + y0), point(dx + x1, dy + y1), point(dx + x0, dy + y1)]
        draw.line(corners + [corners[0]], fill=(245, 158, 11), width=2)

    for hole in item.holes:
        part = next(part for part in item.parts if part.id == hole.part_id)
        offset_x = next(x for p, x, _ in placed if p.id == part.id)
        radius = hole.radius * scale
        cx, cy = point(offset_x + hole.x, hole.y)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(22, 163, 74), width=3)

    draw.text((margin, 12), f"{item.id} {item.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{item.material.kind} {item.thickness:g} mm　{item.width:.0f}×{item.height:.0f} mm　{len(item.parts)} 件下料",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text((margin, height_px - 28), NOTE, fill=(107, 114, 128), font=font(15))
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_plan(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=2, cell_width=620)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import WoodDoorProcessEngine

    items = WoodDoorProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text((14, image.height - 46), f"{items[0].name}　{len(items)} 种单件", fill=(71, 85, 105), font=font(18))
    return shrink(png_bytes(image), width=width)
