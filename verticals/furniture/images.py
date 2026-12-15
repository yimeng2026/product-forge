"""交付文档用的图片：柜体正视图（示意）与每张大板的排版图。

用 Pillow 生成 PNG，按 200 DPI 输出：页面内容宽 160 mm，对应 1260 像素，
插入 A4 文档后正好是 200 DPI。中文必须用系统里的中文字体绘制，缺字体时直接报错，
不输出方框。
"""

from __future__ import annotations

import io
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageDraw, ImageFont

from .model import Panel
from .process import DOOR_GAP, DRAWER_GAP, HANDLE_EDGE, SHELF_ZONE_CLEARANCE

DPI = 200
PX_PER_MM = DPI / 25.4
CONTENT_WIDTH_MM = 160.0  # A4 页面内容宽度
CONTENT_WIDTH_PX = int(CONTENT_WIDTH_MM * PX_PER_MM)  # 1259 像素，插入后略低于 200 DPI
THUMBNAIL_WIDTH = 420
DISCLAIMER = "示意图，非渲染效果图"

_INK = (17, 24, 39)
_GRAY = (107, 114, 128)
_CARCASS = (243, 244, 246)
_DOOR = (238, 224, 196)
_DRAWER = (229, 231, 235)
_PALETTE = ("#dbeafe", "#fde68a", "#bbf7d0", "#fecaca", "#e9d5ff", "#fed7aa", "#bae6fd", "#d9f99d")

# (常规字体, 粗体字体或 None, 字体集内的索引)
_CANDIDATES: tuple[tuple[str, str | None, int], ...] = (
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 2),
    ("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc", 2),
    ("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf", "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", None, 0),
    ("/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc", None, 0),
    ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/PingFang.ttc", 0),
    ("/System/Library/Fonts/STHeiti Light.ttc", None, 0),
    ("/Library/Fonts/Arial Unicode.ttf", None, 0),
    ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc", 0),
    ("C:/Windows/Fonts/simhei.ttf", None, 0),
    ("C:/Windows/Fonts/simsun.ttc", None, 0),
)


class FontNotFound(RuntimeError):
    """系统里找不到可以绘制中文的字体。"""


@lru_cache(maxsize=None)
def find_cjk_font(bold: bool = False) -> tuple[str, int]:
    """返回（字体文件, 字体集索引）。先查常见路径，再用 fontconfig 兜底。"""
    for regular, heavy, index in _CANDIDATES:
        path = heavy if bold and heavy else regular
        if Path(path).is_file():
            return path, index
    for pattern in (f"sans:{'bold:' if bold else ''}lang=zh-cn", "sans:lang=zh-cn"):
        try:
            proc = subprocess.run(["fc-match", "-f", "%{file}\n%{index}", pattern], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            break
        if proc.returncode == 0:
            file, _, index = proc.stdout.partition("\n")
            if Path(file.strip()).is_file():
                return file.strip(), int(index.strip() or 0)
    raise FontNotFound(
        "找不到可用的中文字体，图片里的中文会显示成方框。请先安装中文字体："
        "Debian/Ubuntu 执行 apt-get install fonts-noto-cjk；Windows 与 macOS 自带。"
    )


@lru_cache(maxsize=None)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path, index = find_cjk_font(bold)
    return ImageFont.truetype(path, size, index=index)


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", dpi=(DPI, DPI))
    return buffer.getvalue()


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[index : index + 2], 16) for index in (1, 3, 5))  # type: ignore[return-value]


def _dashed(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float], fill: tuple[int, int, int]) -> None:
    (x0, y0), (x1, y1) = start, end
    length = max(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5, 1.0)
    step, dash = 14.0, 8.0
    position = 0.0
    while position < length:
        end_position = min(position + dash, length)
        draw.line(
            [(x0 + (x1 - x0) * position / length, y0 + (y1 - y0) * position / length),
             (x0 + (x1 - x0) * end_position / length, y0 + (y1 - y0) * end_position / length)],
            fill=fill,
            width=1,
        )
        position += step


def _draw_cabinet(
    draw: ImageDraw.ImageDraw,
    cabinet: Mapping[str, Any],
    thickness: float,
    scale: float,
    margin: float,
    baseline: float,
) -> None:
    """一个柜体的正视图。位置按构造约定推算，只作示意。"""
    width, depth, height = cabinet["width"], cabinet["depth"], cabinet["height"]
    carcass = cabinet.get("carcass", {})
    plinth = float(carcass.get("plinth_height", 0))
    drawers = cabinet.get("drawers", [])
    doors = cabinet.get("doors", [])

    def px(x: float, z: float) -> tuple[float, float]:
        return margin + (cabinet["x"] + x) * scale, baseline - (cabinet["z"] + z) * scale

    def box(x0: float, z0: float, x1: float, z1: float, fill: Any = None, outline: Any = _INK) -> None:
        (left, top), (right, bottom) = px(x0, z1), px(x1, z0)
        draw.rectangle([left, top, right, bottom], fill=fill, outline=outline, width=1)

    box(0, 0, width, height, fill=_CARCASS)  # 柜体
    box(thickness, height - thickness, width - thickness, height, fill="white")  # 顶板
    box(thickness, plinth, width - thickness, plinth + thickness, fill="white")  # 底板
    if plinth:
        box(thickness, 0, width - thickness, plinth)  # 踢脚

    z_cursor = plinth + thickness + DRAWER_GAP
    for drawer in drawers:
        z_cursor += drawer["front_height"] + DRAWER_GAP
    zone_bottom = z_cursor + SHELF_ZONE_CLEARANCE if drawers else plinth + thickness
    shelf_count = int(carcass.get("shelf_count", 0))
    zone = height - thickness - zone_bottom
    for index in range(1, shelf_count + 1):  # 层板
        z = zone_bottom + zone * index / (shelf_count + 1)
        _dashed(draw, px(thickness, z), px(width - thickness, z), _GRAY)

    z = plinth + thickness + DRAWER_GAP
    for drawer in drawers:  # 抽屉
        top = z + drawer["front_height"]
        box(thickness + DRAWER_GAP, z, width - thickness - DRAWER_GAP, top, fill=_DRAWER)
        draw.line([px(width / 2 - 60, z + drawer["front_height"] / 2), px(width / 2 + 60, z + drawer["front_height"] / 2)], fill=_INK, width=3)
        z = top + DRAWER_GAP

    if doors:  # 门：有抽屉时只画轮廓，避免盖住内部抽屉
        door_width = (width - (len(doors) + 1) * DOOR_GAP) / len(doors)
        for index, door in enumerate(doors):
            x0 = DOOR_GAP + index * (door_width + DOOR_GAP)
            box(x0, DOOR_GAP, x0 + door_width, height - DOOR_GAP, fill=None if drawers else _DOOR)
            hinge = door.get("hinge", "left" if index == 0 else "right")
            hinge_x = x0 if hinge == "left" else x0 + door_width
            for hinge_z in (DOOR_GAP + 100, height - DOOR_GAP - 100):  # 铰链位置
                (hx, hy) = px(hinge_x, hinge_z)
                draw.rectangle([hx - 4, hy - 10, hx + 4, hy + 10], fill=_INK)
            handle_x = x0 + door_width - HANDLE_EDGE if hinge == "left" else x0 + HANDLE_EDGE
            handle_z = height / 2 if height < 1200 else min(max(1000.0, 60.0), height - 60.0)
            draw.line([px(handle_x, handle_z - 64), px(handle_x, handle_z + 64)], fill=_INK, width=3)

    label_x, label_y = px(width / 2, height)
    draw.text((label_x, label_y - 20), f"{cabinet['id']} {cabinet['name']}", font=_font(24, bold=True), fill=_INK, anchor="mm")
    _, bottom = px(0, 0)
    draw.text((label_x, bottom + 24), f"{width:g}×{depth:g}×{height:g}", font=_font(20), fill=_GRAY, anchor="mm")


def render_elevation(design: Mapping[str, Any]) -> bytes:
    """全部柜体的正视图（示意图）。返回 PNG 字节。"""
    cabinets = design["cabinets"]
    materials = {item["id"]: item for item in design["materials"]}
    margin, header, footer = 40.0, 110.0, 90.0
    max_height = max(cabinet["z"] + cabinet["height"] for cabinet in cabinets)
    used_width = max(cabinet["x"] + cabinet["width"] for cabinet in cabinets)
    scale = min((CONTENT_WIDTH_PX - 2 * margin) / used_width, 1300.0 / max_height)
    baseline = header + max_height * scale
    height = round(baseline + footer)
    image = Image.new("RGB", (CONTENT_WIDTH_PX, height), "white")
    draw = ImageDraw.Draw(image)
    draw.text((margin, 16), "柜体正视图", font=_font(30, bold=True), fill=_INK)
    for cabinet in cabinets:
        _draw_cabinet(draw, cabinet, float(materials[cabinet["material"]]["thickness"]), scale, margin, baseline)
    draw.text((CONTENT_WIDTH_PX / 2, height - 40), DISCLAIMER, font=_font(24), fill=_GRAY, anchor="mm")
    return _png(image)


def render_thumbnail(design: Mapping[str, Any], *, width: int = THUMBNAIL_WIDTH) -> bytes:
    """柜体正视图的缩略图（示意图），用于总目录。返回 PNG 字节。"""
    full = Image.open(io.BytesIO(render_elevation(design)))
    thumb = full.resize((width, round(full.height * width / full.width)), Image.LANCZOS)
    return _png(thumb)


def render_sheet(sheet: Mapping[str, Any], panels: Mapping[str, Panel], *, kerf: float, trim: float) -> bytes:
    """一张大板的排版图。返回 PNG 字节。"""
    margin, header = 30.0, 56.0
    length, sheet_width = sheet["length_mm"], sheet["width_mm"]
    scale = (CONTENT_WIDTH_PX - 2 * margin) / length
    height = round(header + sheet_width * scale + margin)
    image = Image.new("RGB", (CONTENT_WIDTH_PX, height), "white")
    draw = ImageDraw.Draw(image)
    placements = sheet["placements"]
    used = sum(item["length_mm"] * item["width_mm"] for item in placements)
    title = (
        f"{sheet['sheet_id']} · {sheet['material_name']} · {length:g}×{sheet_width:g} mm · "
        f"{len(placements)} 件 · 利用率 {used / (length * sheet_width):.1%}"
    )
    draw.text((margin, 14), title, font=_font(24, bold=True), fill=_INK)
    left, top = margin, header
    right, bottom = margin + length * scale, header + sheet_width * scale
    draw.rectangle([left, top, right, bottom], fill="white", outline=_INK, width=2)
    _dashed(draw, (left + trim * scale, top + trim * scale), (right - trim * scale, top + trim * scale), _GRAY)
    _dashed(draw, (right - trim * scale, top + trim * scale), (right - trim * scale, bottom - trim * scale), _GRAY)
    _dashed(draw, (right - trim * scale, bottom - trim * scale), (left + trim * scale, bottom - trim * scale), _GRAY)
    _dashed(draw, (left + trim * scale, bottom - trim * scale), (left + trim * scale, top + trim * scale), _GRAY)
    fill = _rgb(_PALETTE[sum(map(ord, sheet["material_id"])) % len(_PALETTE)])
    for item in placements:
        x, y = left + item["x_mm"] * scale, top + item["y_mm"] * scale
        w, h = item["length_mm"] * scale, item["width_mm"] * scale
        draw.rectangle([x, y, x + w, y + h], fill=fill, outline=(55, 65, 81), width=1)
        if w >= 90 and h >= 40:
            name = item["part_id"]
            while draw.textlength(name, font=_font(18)) > w - 10 and len(name) > 4:
                name = name[:-2] + "…"
            draw.text((x + w / 2, y + h / 2 - (10 if h >= 64 else 0)), name, font=_font(18), fill=_INK, anchor="mm")
            if h >= 64:
                dims = f"{item['length_mm']:g}×{item['width_mm']:g}" + (" 旋转" if item["rotated"] else "")
                draw.text((x + w / 2, y + h / 2 + 12), dims, font=_font(15), fill=_GRAY, anchor="mm")
        if item["grain_aligned"] and w >= 50 and h >= 24:  # 纹理方向
            draw.line([x + 8, y + 10, x + 34, y + 10], fill=_GRAY, width=2)
            draw.polygon([(x + 34, y + 5), (x + 44, y + 10), (x + 34, y + 15)], fill=_GRAY)
    return _png(image)
