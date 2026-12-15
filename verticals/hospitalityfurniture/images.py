"""酒店家具示意图与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .dxf import edge_points, part_layout
from .model import Item

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
ITEM_LIMIT = 4


def render_plan(item: Item, *, width_px: int = 900) -> bytes:
    placed, width, height = part_layout(item)
    margin = 80
    scale = (width_px - 2 * margin) / max(width, 1.0)
    body_height = int(height * scale)
    height_px = body_height + 2 * margin + 80
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 60)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (height - y) * scale)

    for part, dx, dy in placed:
        corners = [point(dx, dy), point(dx + part.length, dy), point(dx + part.length, dy + part.width), point(dx, dy + part.width)]
        draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)
        for side in part.edge_sides:
            points = edge_points(part, dx, dy, side)
            draw.line([point(*points[0]), point(*points[1])], fill=(37, 99, 235), width=2)
        draw.text(point(dx + 8, dy + part.width - 30), part.key, fill=(71, 85, 105), font=font(14))

    offsets = {part.id: dx for part, dx, _ in placed}
    for opening in item.openings:
        dx = offsets.get(opening.part_id)
        if dx is None:
            continue
        corners = [
            point(dx + opening.x, opening.y),
            point(dx + opening.x + opening.width, opening.y),
            point(dx + opening.x + opening.width, opening.y + opening.height),
            point(dx + opening.x, opening.y + opening.height),
        ]
        draw.line(corners + [corners[0]], fill=(220, 38, 38), width=3)
        draw.text(point(dx + opening.x + 8, opening.y + 10), "BASIN", fill=(153, 27, 27), font=font(14))

    for hole in item.holes:
        part = next(part for part in item.parts if part.id == hole.part_id)
        offset_x = offsets[part.id]
        radius = max(hole.radius * scale, 2.0)
        cx, cy = point(offset_x + hole.x, hole.y)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(22, 163, 74), width=2)

    draw.text((margin, 12), f"{item.id} {item.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"柜体 {item.body.kind} {item.body.thickness:g}　门板 {item.door.kind} {item.door.thickness:g}　"
        f"{item.width:.0f}×{item.height:.0f}×{item.depth:.0f} mm　饰面 {item.veneer_area_m2:.2f} m²",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text((margin, height_px - 28), NOTE, fill=(107, 114, 128), font=font(15))
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_plan(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=1, cell_width=760)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import HospitalityFurnitureProcessEngine

    items = HospitalityFurnitureProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text(
        (14, image.height - 46),
        f"{items[0].name}　{items[0].body.kind}　饰面 {items[0].veneer_area_m2:.2f} m²　{len(items)} 种单件",
        fill=(71, 85, 105),
        font=font(18),
    )
    return shrink(png_bytes(image), width=width)
