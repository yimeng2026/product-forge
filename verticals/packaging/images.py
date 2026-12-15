"""包装/纸箱展开示意图与目录缩略图（Pillow）。"""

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
    scale = (width_px - 2 * margin) / max(item.blank_width, 1.0)
    height_px = int(item.blank_height * scale) + 2 * margin + 60
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 40)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (item.blank_height - y) * scale)

    corners = [point(0, 0), point(item.blank_width, 0), point(item.blank_width, item.blank_height), point(0, item.blank_height)]
    draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)

    if item.print_colors > 0 and item.print_area_m2 > 0:
        inset = max(item.bleed, 2.0)
        if item.blank_width > 3 * inset and item.blank_height > 3 * inset:
            area = [
                point(inset, inset),
                point(item.blank_width - inset, inset),
                point(item.blank_width - inset, item.blank_height - inset),
                point(inset, item.blank_height - inset),
            ]
            draw.line(area + [area[0]], fill=(37, 99, 235), width=2)
            draw.text(point(inset + 6, item.blank_height - 28), f"PRINT {item.print_colors}C", fill=(37, 99, 235), font=font(15))

    for crease in item.creases:
        if crease.orientation == "v":
            start, end = point(crease.offset, 0), point(crease.offset, item.blank_height)
        else:
            start, end = point(0, crease.offset), point(item.blank_width, crease.offset)
        draw.line([start, end], fill=(220, 38, 38), width=2)

    draw.text((margin, 12), f"{item.id} {item.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{item.material.label}　展开 {item.blank_width:.0f}×{item.blank_height:.0f} mm　压痕 {len(item.creases)} 条",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text((margin, height_px - 28), NOTE + "：蓝框为印刷区，红线为压痕线", fill=(107, 114, 128), font=font(15))
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_plan(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=2, cell_width=620)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import PackagingProcessEngine

    items = PackagingProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text((14, image.height - 46), f"{items[0].label}　{len(items)} 种单件", fill=(71, 85, 105), font=font(18))
    return shrink(png_bytes(image), width=width)
