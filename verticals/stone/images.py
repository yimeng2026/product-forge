"""石材/玻璃单件平面示意图与目录缩略图（Pillow）。"""

from __future__ import annotations

import io
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .model import Piece

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
PART_LIMIT = 6


def render_plan(piece: Piece, *, width_px: int = 900) -> bytes:
    margin = 80
    scale = (width_px - 2 * margin) / max(piece.width, 1.0)
    height_px = int(piece.height * scale) + 2 * margin + 60
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    origin = (margin, margin + 40)

    def point(x: float, y: float) -> tuple[float, float]:
        return (origin[0] + x * scale, origin[1] + (piece.height - y) * scale)

    corners = [point(0, 0), point(piece.width, 0), point(piece.width, piece.height), point(0, piece.height)]
    draw.line(corners + [corners[0]], fill=(31, 41, 55), width=3)

    edges = {
        "L1": ((0, 0), (piece.width, 0)),
        "L2": ((0, piece.height), (piece.width, piece.height)),
        "W1": ((0, 0), (0, piece.height)),
        "W2": ((piece.width, 0), (piece.width, piece.height)),
    }
    for edge in piece.profiled_edges:
        (x0, y0), (x1, y1) = edges[edge]
        draw.line([point(x0, y0), point(x1, y1)], fill=(37, 99, 235), width=7)

    for cutout in piece.cutouts:
        x0, y0, x1, y1 = cutout.bounds
        corners = [point(x0, y0), point(x1, y0), point(x1, y1), point(x0, y1)]
        draw.line(corners + [corners[0]], fill=(220, 38, 38), width=3)
        cx, cy = point((x0 + x1) / 2, (y0 + y1) / 2)
        label = cutout.kind
        draw.text((cx - 26, cy - 8), label, fill=(220, 38, 38), font=font(16))

    for hole in piece.holes:
        radius = hole.diameter / 2 * scale
        cx, cy = point(hole.x, hole.y)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=(22, 163, 74), width=3)

    for chamfer in piece.chamfers:
        draw.text((origin[0] + 6, height_px - 52), f"倒角 {chamfer.size:g} mm", fill=(180, 83, 9), font=font(15))

    draw.text((margin, 12), f"{piece.id} {piece.name}", fill=(17, 24, 39), font=font(24, bold=True))
    draw.text(
        (margin, 46),
        f"{piece.material.kind} {piece.material.thickness:g} mm　{piece.width:.0f}×{piece.height:.0f} mm　边 {piece.edge_profile}",
        fill=(71, 85, 105),
        font=font(17),
    )
    draw.text((margin, height_px - 28), NOTE, fill=(107, 114, 128), font=font(15))
    return png_bytes(image)


def render_piece_overview(pieces: Sequence[Piece], *, limit: int = PART_LIMIT) -> bytes:
    tiles = [(render_plan(piece, width_px=760), f"{piece.id} {piece.name}") for piece in pieces[:limit]]
    return grid_image(tiles, columns=2, cell_width=620)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import StoneProcessEngine

    pieces = StoneProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_plan(pieces[0], width_px=760)))
    draw = ImageDraw.Draw(image)
    draw.text((14, image.height - 46), f"{pieces[0].category}　{len(pieces)} 种单件", fill=(71, 85, 105), font=font(18))
    return shrink(png_bytes(image), width=width)
