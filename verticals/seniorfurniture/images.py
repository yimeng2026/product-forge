"""养老家具示意图与目录缩略图（Pillow）。

所有矩形与椭圆坐标都先归一化（取 min/max），避免 y 轴翻转后出现 y1 < y0。
"""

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


def _box(point, x0: float, y0: float, x1: float, y1: float) -> list[float]:
    """把模型坐标的两个对角点映射到像素并归一化，保证 x0 ≤ x1、y0 ≤ y1。"""
    ax, ay = point(x0, y0)
    bx, by = point(x1, y1)
    return [min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)]


def _circle(cx: float, cy: float, radius: float) -> list[float]:
    return [cx - radius, cy - radius, cx + radius, cy + radius]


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
        draw.rectangle(_box(point, dx, dy, dx + part.length, dy + part.width), outline=(31, 41, 55), width=3)
        for side in part.edge_band_sides:
            start, end = side_segment(part, side, 2.0, dx, dy)
            draw.line([point(*start), point(*end)], fill=(217, 119, 6), width=2)
        draw.text(
            point(dx + 8, dy + part.width - 30),
            f"{part.key} ×{part.quantity}",
            fill=(71, 85, 105),
            font=font(14),
        )

    by_id = {part.id: (dx, dy) for part, dx, dy in placed}
    for opening in item.openings:
        offset = by_id.get(opening.part_id)
        if offset is None:
            continue
        dx, dy = offset
        draw.rectangle(
            _box(
                point,
                dx + opening.x,
                dy + opening.y,
                dx + opening.x + opening.length,
                dy + opening.y + opening.width,
            ),
            outline=(220, 38, 38),
            width=3,
        )

    for hole in item.holes:
        offset = by_id.get(hole.part_id)
        if offset is None:
            continue
        dx, dy = offset
        radius = max(hole.radius * scale, 2.0)
        cx, cy = point(dx + hole.x, dy + hole.y)
        colour = (22, 163, 74) if hole.kind in ("drain", "cable") else (37, 99, 235)
        draw.ellipse(_circle(cx, cy, radius), outline=colour, width=2)

    draw.text((margin, 12), f"{item.id} {item.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{item.material.kind} {item.thickness:g} mm　{item.width:.0f}×{item.depth:.0f}×{item.height:.0f} mm　"
        f"{item.emission_grade}　部件 {item.part_count}　孔 {item.hole_count}",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text(
        (margin, height_px - 28),
        f"橙线＝封边　红框＝台面开孔　绿圈＝排水/走线孔　蓝圈＝拉手/铰链孔　·　{NOTE}",
        fill=(107, 114, 128),
        font=font(15),
    )
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_plan(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=1, cell_width=760)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import SeniorFurnitureProcessEngine

    items = SeniorFurnitureProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text(
        (14, image.height - 46),
        f"{items[0].name}　{items[0].category}　{items[0].weight_kg:.1f} kg",
        fill=(71, 85, 105),
        font=font(18),
    )
    return shrink(png_bytes(image), width=width)
