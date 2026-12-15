"""铝型材/门窗示意图：立面分割、型材节点与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .model import CATEGORY_SPEC, Item

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
ITEM_LIMIT = 4
INK = (17, 24, 39)
GRAY = (71, 85, 105)
LIGHT = (148, 163, 184)
GLASS = (191, 219, 254)
FRAME = (51, 65, 85)


def _text(draw: ImageDraw.ImageDraw, xy: tuple[float, float], value: str, size: int, *, color=INK, bold: bool = False) -> None:
    draw.text(xy, value, fill=color, font=font(size, bold=bold))


def _box(first: tuple[float, float], second: tuple[float, float]) -> list[float]:
    """把两个角点规整成 PIL 需要的 (x0, y0, x1, y1)。"""
    return [
        min(first[0], second[0]),
        min(first[1], second[1]),
        max(first[0], second[0]),
        max(first[1], second[1]),
    ]


def render_elevation(item: Item, *, width_px: int = 900) -> bytes:
    margin = 80
    header = 92
    footer = 34
    if item.category == "sill_board":
        body_width = item.width
        body_height = item.height
    else:
        body_width = item.frame_width
        body_height = item.frame_height
    scale = (width_px - 2 * margin) / max(body_width, 1.0)
    height_px = int(body_height * scale) + header + footer + margin
    image = Image.new("RGB", (width_px, max(height_px, 260)), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, header)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (body_height - y) * scale)

    if item.category == "sill_board":
        corners = [point(0, 0), point(body_width, body_height)]
        draw.rectangle(_box(corners[0], corners[1]), fill=(241, 245, 249), outline=FRAME, width=3)
        _text(draw, (margin + 12, header + 12), f"窗台板 {body_width:.0f}×{body_height:.0f}", 15)
    else:
        # 洞口与安装间隙
        gap = (item.width - item.frame_width) / 2.0
        opening = _box(point(-gap, -gap), point(item.width, item.height))
        draw.rectangle(opening, outline=(203, 213, 225), width=1)
        frame = _box(point(0, 0), point(item.frame_width, item.frame_height))
        draw.rectangle(frame, fill=(248, 250, 252), outline=FRAME, width=4)
        inner = _box(
            point(item.profile.face_width, item.profile.face_width),
            point(item.frame_width - item.profile.face_width, item.frame_height - item.profile.face_width),
        )
        draw.rectangle(inner, outline=LIGHT, width=2)

        face = item.profile.face_width
        # 中梃与横梃
        for column in range(1, item.columns):
            x = face + column * item.cell_width
            draw.line([point(x, face), point(x, item.frame_height - face)], fill=FRAME, width=3)
        for row in range(1, item.rows):
            y = face + row * item.cell_height
            draw.line([point(face, y), point(item.frame_width - face, y)], fill=FRAME, width=3)

        for index, pane in enumerate(item.panes):
            if item.opening == "sliding":
                cell = index // 2
                offset = index % 2
                col, row = cell % item.columns, cell // item.columns
                cell_x = face + col * item.cell_width
                cell_y = face + row * item.cell_height
                x = cell_x + offset * item.cell_width / 2.0 + (item.cell_width / 2.0 - pane.width) / 2.0
                y = cell_y + (item.cell_height - pane.height) / 2.0
                rect = _box(point(x, y), point(x + pane.width, y + pane.height))
                draw.rectangle(rect, fill=GLASS, outline=(37, 99, 235), width=2)
                draw.line([(rect[0], rect[1]), (rect[2], rect[3])], fill=(147, 197, 253), width=1)
            else:
                col, row = index % item.columns, index // item.columns
                cell_x = face + col * item.cell_width
                cell_y = face + row * item.cell_height
                x = cell_x + (item.cell_width - pane.width) / 2.0
                y = cell_y + (item.cell_height - pane.height) / 2.0
                rect = _box(point(x, y), point(x + pane.width, y + pane.height))
                draw.rectangle(rect, fill=GLASS, outline=(37, 99, 235), width=2)
                if pane.role == "开启扇玻璃":
                    draw.line([(rect[0], rect[1]), (rect[2], rect[3])], fill=(249, 115, 22), width=2)
                    draw.line([point(x, y + pane.height), point(x + pane.width, y)], fill=(249, 115, 22), width=1)
            _text(draw, (rect[0] + 4, rect[1] + 4), pane.id.split("-")[-1], 9, color=(30, 64, 175))

        # 尺寸线
        dim_y = header - 22
        draw.line([(origin[0], dim_y), (origin[0] + body_width * scale, dim_y)], fill=GRAY, width=1)
        _text(draw, (origin[0] + body_width * scale / 2 - 50, dim_y - 22), f"W {item.width:.0f}", 13, color=GRAY)
        draw.line([(margin - 24, origin[1]), (margin - 24, origin[1] + body_height * scale)], fill=GRAY, width=1)
        _text(draw, (margin - 70, origin[1] + body_height * scale / 2), f"H {item.height:.0f}", 13, color=GRAY)

    _text(draw, (margin, 14), f"{item.id} {item.name}", 24, bold=True)
    _text(
        draw,
        (margin, 48),
        f"{CATEGORY_SPEC[item.category]['label']}　{item.width:.0f}×{item.height:.0f} mm　"
        f"{item.profile.series} 系列 {item.profile.wall_thickness:g} mm　"
        f"玻璃 {item.glass.build if item.glass else '—'}",
        15,
        color=GRAY,
    )
    _text(
        draw,
        (margin, max(height_px - 26, header + 10)),
        f"青框＝玻璃　橙线＝开启方向　{NOTE}",
        13,
        color=(107, 114, 128),
    )
    return png_bytes(image)


def render_node(item: Item, *, width_px: int = 760) -> bytes:
    """型材节点示意：外框断面、玻璃、压条、密封胶条与排水孔。"""
    image = Image.new("RGB", (width_px, 460), "white")
    draw = ImageDraw.Draw(image)
    _text(draw, (28, 16), f"{item.id} 节点示意", 22, bold=True)
    _text(
        draw,
        (28, 48),
        f"{item.profile.series} 系列 {item.profile.alloy} 壁厚 {item.profile.wall_thickness:g} mm　"
        f"玻璃 {item.glass.build if item.glass else '—'}　排水孔 Ø{item.drain_hole_diameter:g}",
        14,
        color=GRAY,
    )

    left, top, width, height = 70, 110, 170, 270
    draw.rectangle([left, top, left + width, top + height], outline=FRAME, width=4)
    draw.rectangle([left + 22, top + 22, left + width - 22, top + height - 22], outline=LIGHT, width=2)
    draw.line([(left + 22, top + 22), (left + 22, top + height - 22)], fill=FRAME, width=2)

    glass_x = left + width + 16
    glass_right = width_px - 60
    lite = 18
    draw.rectangle([glass_x, top + 60, glass_right, top + 60 + lite], fill=GLASS, outline=(37, 99, 235), width=2)
    draw.rectangle([glass_x, top + 60 + lite + 28, glass_right, top + 60 + 2 * lite + 28], fill=GLASS, outline=(37, 99, 235), width=2)
    _text(draw, (glass_x, top + 34), "玻璃（双白玻/中空）", 12, color=(30, 64, 175))
    _text(draw, (glass_x, top + 60 + 2 * lite + 38), f"{item.glass.build if item.glass else '无玻璃'}", 12, color=(30, 64, 175))
    draw.line([(glass_x - 10, top + 60 + lite), (glass_x + 40, top + 60 + lite)], fill=(22, 163, 74), width=3)
    _text(draw, (glass_x + 44, top + 60 + lite - 8), "密封胶条", 11, color=(22, 163, 74))
    draw.rectangle([glass_x - 12, top + 46, glass_x + 4, top + 60], fill=(217, 119, 6))
    _text(draw, (glass_x - 2, top + 20), "压条", 11, color=(180, 83, 9))

    draw.ellipse([left + 38, top + height - 34, left + 38 + 14, top + height - 20], outline=(220, 38, 38), width=2)
    _text(draw, (left + 58, top + height - 38), f"排水孔 Ø{item.drain_hole_diameter:g}", 11, color=(185, 28, 28))
    _text(draw, (left, top + height + 18), "外框型材断面", 13, color=GRAY)
    _text(draw, (width_px - 250, 420), NOTE, 12, color=(107, 114, 128))
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_elevation(item, width_px=760), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=1, cell_width=760)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import AluminumProcessEngine

    items = AluminumProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_elevation(items[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    _text(
        draw,
        (14, image.height - 44),
        f"{items[0].name}　{items[0].width:.0f}×{items[0].height:.0f}　{items[0].profile.series} 系列",
        17,
        color=GRAY,
    )
    return shrink(png_bytes(image), width=width)
