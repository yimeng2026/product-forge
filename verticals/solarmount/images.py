"""光伏支架结构示意图：立面、剖面与受力示意（Pillow）。

示意图只表达构件布置与荷载方向，不是渲染效果图。
"""

from __future__ import annotations

import io
import math
from typing import Mapping, Sequence

from PIL import Image, ImageDraw

from core.fab.images import font, grid_image, png_bytes, thumbnail as shrink

from .model import Item, section_of

NOTE = "示意图，非渲染效果图"
THUMBNAIL_WIDTH = 320
ITEM_LIMIT = 3

INK = (31, 41, 55)
STEEL = (51, 65, 85)
ALUMINUM = (13, 148, 136)
CONCRETE = (120, 113, 108)
LOAD = (220, 38, 38)
DIM = (71, 85, 105)
GROUND = (22, 101, 52)


def _canvas(width_px: int, height_px: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (width_px, height_px), "white")
    return image, ImageDraw.Draw(image)


def _box(first: tuple[float, float], second: tuple[float, float]) -> list[float]:
    """把任意两个对角点整理成 Pillow 要求的 (x0, y0, x1, y1)。"""
    return [
        min(first[0], second[0]),
        min(first[1], second[1]),
        max(first[0], second[0]),
        max(first[1], second[1]),
    ]


def render_elevation(item: Item, *, width_px: int = 1100) -> bytes:
    """支架立面：立柱、横梁、斜撑、组件带与基础。"""
    margin = 90
    top = 96
    span = max(item.span, 1.0)
    module_band = 0.35 * item.module_length
    ground_y = item.height + max(module_band, 260.0)
    scale = (width_px - 2 * margin) / span
    body = int(ground_y * scale)
    height_px = body + top + margin
    image, draw = _canvas(width_px, height_px)

    def point(x: float, y: float) -> tuple[float, float]:
        return (margin + x * scale, top + (ground_y - y) * scale)

    # 地面
    draw.line([(margin - 30, top + ground_y * scale), (width_px - margin + 30, top + ground_y * scale)], fill=GROUND, width=3)
    for tick in range(0, 12):
        x = margin - 30 + tick * (width_px - 2 * margin + 60) / 11
        draw.line([(x, top + ground_y * scale), (x - 14, top + ground_y * scale + 14)], fill=(134, 239, 172), width=2)

    beam_y = item.height
    post_color = ALUMINUM if item.material.is_aluminum else STEEL
    post_count = max(item.post_count, 2)
    post_positions = [span * index / (post_count - 1) for index in range(post_count)] if post_count > 1 else [0.0, span]
    for x in post_positions:
        draw.line([point(x, 0), point(x, beam_y)], fill=post_color, width=8)
        draw.rectangle(_box(point(x - 55, 0), point(x + 55, 70)), fill=(226, 232, 240), outline=CONCRETE, width=2)
    if item.foundation is not None:
        for x in post_positions:
            half = item.foundation.length / 2.0
            draw.rectangle(
                _box(point(x - half, -item.foundation.depth * 0.35), point(x + half, -20)),
                fill=(231, 229, 228),
                outline=CONCRETE,
                width=2,
            )

    draw.line([point(0, beam_y), point(span, beam_y)], fill=STEEL, width=7)
    for index in range(1, item.beam_count):
        x = span * index / max(item.beam_count - 1, 1)
        draw.ellipse(_box(point(x - 12, beam_y - 12), point(x + 12, beam_y + 12)), outline=STEEL, width=2)

    for x in post_positions:
        draw.line([point(x, 0), point(min(x + span * 0.3, span), beam_y)], fill=(180, 83, 9), width=4)
        draw.line([point(x, 0), point(max(x - span * 0.3, 0.0), beam_y)], fill=(180, 83, 9), width=4)

    # 组件带（随倾角的投影高度）
    band_top = beam_y + module_band * math.cos(math.radians(min(item.tilt, 60.0)))
    draw.polygon(
        [point(0, beam_y), point(span, beam_y), point(span, band_top), point(0, band_top)],
        outline=(30, 64, 175),
        fill=(219, 234, 254) if item.material.is_aluminum else (224, 231, 255),
    )
    for index in range(1, item.modules_per_row):
        x = span * index / item.modules_per_row
        draw.line([point(x, beam_y), point(x, band_top)], fill=(96, 165, 250), width=1)

    draw.text((margin, 18), f"{item.id} {item.name} 立面", fill=INK, font=font(24, bold=True))
    draw.text(
        (margin, 50),
        f"{item.material.kind} t{item.material.thickness:g}　跨度 {item.span:g} mm　立柱高 {item.height:g} mm　"
        f"{item.beam_count} 根横梁　{item.post_count} 根立柱",
        fill=DIM,
        font=font(16),
    )
    draw.text((margin, height_px - 26), NOTE, fill=(107, 114, 128), font=font(14))
    return png_bytes(image)


def render_section(item: Item, *, width_px: int = 1100) -> bytes:
    """支架剖面：倾角、组件、横梁截面与基础埋深。"""
    margin = 90
    top = 96
    depth = max(item.module_length * max(item.rows, 1), 1200.0)
    scale = (width_px - 2 * margin) / depth
    ground_y = item.height + depth * math.sin(math.radians(item.tilt)) + 200.0
    height_px = int(ground_y * scale) + top + margin
    image, draw = _canvas(width_px, height_px)

    def point(x: float, y: float) -> tuple[float, float]:
        return (margin + x * scale, top + (ground_y - y) * scale)

    draw.line([(margin - 30, top + ground_y * scale), (width_px - margin + 30, top + ground_y * scale)], fill=GROUND, width=3)
    draw.line([point(0, 0), point(0, item.height)], fill=STEEL, width=9)

    angle = math.radians(min(item.tilt, 60.0))
    run = depth
    rise = run * math.sin(angle) if item.tilt > 0 else 0.0
    start = (0.0, item.height)
    end = (run * math.cos(angle), item.height + rise)
    draw.line([point(*start), point(*end)], fill=(37, 99, 235), width=9)
    for index in range(item.modules_per_row):
        t = (index + 0.5) / item.modules_per_row
        x = start[0] + (end[0] - start[0]) * t
        y = start[1] + (end[1] - start[1]) * t
        draw.ellipse(_box(point(x - 40, y - 40), point(x + 40, y + 40)), outline=(96, 165, 250), width=2)

    if item.foundation is not None:
        half = item.foundation.length / 2.0
        draw.rectangle(
            _box(point(-half, -item.foundation.depth * 0.35), point(half, -20)),
            fill=(231, 229, 228),
            outline=CONCRETE,
            width=3,
        )
        draw.text(point(-half, -item.foundation.depth * 0.35) , f"{item.foundation.grade} {item.foundation.volume_m3:.2f} m³", fill=CONCRETE, font=font(14))

    draw.text((margin, 18), f"{item.id} {item.name} 剖面", fill=INK, font=font(24, bold=True))
    draw.text(
        (margin, 50),
        f"倾角 {item.tilt:g}°　组件 {item.module_length:g}×{item.module_width:g} mm　{max(item.rows, 1)} 排　"
        f"埋深 {item.foundation.depth if item.foundation else 0:g} mm",
        fill=DIM,
        font=font(16),
    )
    draw.text((margin, height_px - 26), NOTE, fill=(107, 114, 128), font=font(14))
    return png_bytes(image)


def render_load_diagram(item: Item, *, width_px: int = 1100) -> bytes:
    """受力示意：横梁均布荷载、弯矩与立柱轴压，右侧画截面与校核值。"""
    margin = 90
    height_px = 620
    image, draw = _canvas(width_px, height_px)
    beam_left = margin
    beam_right = width_px - margin - 300
    beam_y = 300

    draw.line([(beam_left, beam_y), (beam_right, beam_y)], fill=STEEL, width=10)
    for x in (beam_left, beam_right):
        draw.polygon([(x, beam_y + 8), (x - 22, beam_y + 48), (x + 22, beam_y + 48)], outline=INK, fill=(226, 232, 240))
    count = 14
    for index in range(count + 1):
        x = beam_left + (beam_right - beam_left) * index / count
        draw.line([(x, beam_y - 70), (x, beam_y - 8)], fill=LOAD, width=2)
        draw.polygon([(x - 5, beam_y - 8), (x + 5, beam_y - 8), (x, beam_y + 2)], fill=LOAD)
    draw.text((beam_left, beam_y - 96), f"q = {item.beam_line_load:.2f} kN/m（控制荷载 {item.loads.control_kpa:.2f} kPa × {item.beam_spacing:g} mm）", fill=LOAD, font=font(16))
    draw.text((beam_left, beam_y + 64), f"L = {item.span:g} mm", fill=DIM, font=font(16))
    draw.text((beam_left, beam_y + 92), f"M = qL²/8 = {item.beam_moment:.2f} kN·m", fill=DIM, font=font(16))

    panel_x = beam_right + 34
    draw.text((panel_x, 26), "截面与校核", fill=INK, font=font(20, bold=True))
    section_key = item.sections.get("beam")
    lines = [
        f"横梁 {section_key or '无'}",
        f"W = {item.beam_section.modulus_mm3:,.0f} mm³" if item.beam_section else "W = -",
        f"σ = {item.beam_stress:.1f} MPa ≤ {item.material.strength_mpa:.0f} MPa",
        f"δ = {item.beam_deflection:.2f} mm ≤ {item.span / item.deflection_limit:.1f} mm",
        "",
        f"立柱 {item.sections.get('post', '无')}",
        f"N = {item.post_axial:.2f} kN",
        f"N/(φA) = {item.post_stress:.1f} MPa",
        "",
        f"镀锌层 {item.zinc_um:g} μm（{item.loads.exposure}）",
        f"基础 {item.concrete_volume_m3:.3f} m³（需 {item.required_foundation_volume:.3f} m³）",
    ]
    y = 66
    for line in lines:
        draw.text((panel_x, y), line, fill=(51, 65, 85), font=font(15))
        y += 25

    if item.beam_section is not None:
        section = section_of(item.sections["beam"])
        box_top = 410
        if section.shape == "C":
            h, w = 120, 70
            draw.rectangle([panel_x, box_top, panel_x + w, box_top + h], outline=INK, width=3)
            draw.rectangle([panel_x - 16, box_top, panel_x, box_top + h], outline=INK, width=3)
        else:
            draw.rectangle([panel_x, box_top, panel_x + 100, box_top + 80], outline=INK, width=3)
            draw.rectangle([panel_x + 10, box_top + 10, panel_x + 90, box_top + 70], outline=(148, 163, 184), width=1)
        draw.text((panel_x, box_top + 92), f"{section.key} h={section.height:g}", fill=DIM, font=font(13))

    draw.text((margin, height_px - 26), NOTE, fill=(107, 114, 128), font=font(14))
    return png_bytes(image)


def render_item_overview(items: Sequence[Item], *, limit: int = ITEM_LIMIT) -> bytes:
    tiles = [(render_elevation(item, width_px=900), f"{item.id} {item.name}") for item in items[:limit]]
    return grid_image(tiles, columns=1, cell_width=900)


def render_thumbnail(design: Mapping[str, object], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    from .process import SolarMountProcessEngine

    items = SolarMountProcessEngine().process(design)  # type: ignore[arg-type]
    image = Image.open(io.BytesIO(render_elevation(items[0], width_px=900)))
    draw = ImageDraw.Draw(image)
    draw.text(
        (14, image.height - 44),
        f"{items[0].name}　{items[0].span:g}×{items[0].height:g}　{len(items)} 种单件",
        fill=(71, 85, 105),
        font=font(18),
    )
    return shrink(png_bytes(image), width=width)
