"""办公家具示意图与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .dxf import part_layout, side_segment
from .model import Item

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
ITEM_LIMIT = 4


def render_plan(item: Item, *, width_px: int = 900) -> bytes:
    placed, width, height = part_layout(item)
    margin = 80
    scale = (width_px - 2 * margin) / max(width, 1.0)
    body = int(height * scale)
    height_px = body + 2 * margin + 80
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 60)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (height - y) * scale)

    for part, dx, dy in placed:
        corners = [
            point(dx, dy),
            point(dx + part.length, dy),
            point(dx + part.length, dy + part.width),
            point(dx, dy + part.width),
        ]
        draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)
        for side in part.edge_band_sides:
            start, end = side_segment(part, side, 2.0, dx, dy)
            draw.line([point(*start), point(*end)], fill=(217, 119, 6), width=2)
        draw.text(point(dx + 8, dy + part.width - 30), f"{part.key} ×{part.quantity}", fill=(71, 85, 105), font=font(14))

    for hole in item.holes:
        part = next((row for row in placed if row[0].id == hole.part_id), None)
        if part is None:
            continue
        offset_x = part[1]
        radius = max(hole.radius * scale, 2.0)
        cx, cy = point(offset_x + hole.x, hole.y)
        colour = (22, 163, 74) if hole.kind == "cable" else (37, 99, 235)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=colour, width=2)

    draw.text((margin, 12), f"{item.id} {item.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{item.material.kind} {item.thickness:g} mm　{item.width:.0f}×{item.depth:.0f}×{item.height:.0f} mm　"
        f"{item.fire_rating}　部件 {len(item.parts)}　孔 {item.hole_count}",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text(
        (margin, height_px - 28),
        f"橙线＝封边　绿圈＝走线孔　蓝圈＝系统孔/铰链孔　·　{NOTE}",
        fill=(107, 114, 128),
        font=font(15),
    )
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_plan(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=1, cell_width=760)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import OfficeFurnitureProcessEngine

    items = OfficeFurnitureProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text(
        (14, image.height - 46),
        f"{items[0].name}　{items[0].category}　{items[0].weight_kg:.1f} kg",
        fill=(71, 85, 105),
        font=font(18),
    )
    return shrink(png_bytes(image), width=width)
