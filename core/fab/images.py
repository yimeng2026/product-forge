"""Pillow 绘图：中文字体解析、PNG 编码、排版图与缩略图。

字体按常见中文字体名查找，找不到时退回 fc-match 的 sans-serif。找不到任何中文字体时
返回 None，调用方据此把 gate 记为未通过，而不是画出一堆方框。
"""

from __future__ import annotations

import io
import subprocess
from functools import lru_cache
from typing import Any, Mapping

from PIL import Image, ImageDraw, ImageFont

DPI = 200
THUMBNAIL_WIDTH = 320

_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
)
_BOLD_HINTS = ("bold", "Bold", "msyhbd", "simhei")


@lru_cache(maxsize=4)
def _font_path(bold: bool) -> str | None:
    for candidate in _CANDIDATES:
        if bold != any(hint in candidate for hint in _BOLD_HINTS):
            continue
        try:
            with open(candidate, "rb"):
                return candidate
        except OSError:
            continue
    try:
        result = subprocess.run(
            ["fc-match", "-f", "%{file}", "sans-serif:lang=zh-cn"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    path = result.stdout.strip()
    return path if result.returncode == 0 and path and "DejaVu" not in path else None


def cjk_font_available() -> bool:
    return _font_path(False) is not None


def font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _font_path(bold) or _font_path(False)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", dpi=(DPI, DPI), optimize=True)
    return buffer.getvalue()


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, width: int, *, bold: bool = False) -> ImageFont.ImageFont:
    while size > 8:
        candidate = font(size, bold=bold)
        if draw.textlength(text, font=candidate) <= width:
            return candidate
        size -= 1
    return font(8, bold=bold)


def render_sheet_png(
    sheet: Mapping[str, Any],
    *,
    trim_mm: float,
    title: str = "",
    width_px: int = 1600,
) -> bytes:
    """把一张板的排版画成 PNG：板轮廓、零件矩形、编号。"""
    length = float(sheet["length_mm"])
    width = float(sheet["width_mm"])
    margin = max(trim_mm, 10.0)
    scale = (width_px - 60) / (length + 2 * margin)
    height_px = int((width + 2 * margin) * scale) + 90
    image = Image.new("RGB", (width_px, height_px), "white")
    draw = ImageDraw.Draw(image)
    label_font = font(max(11, int(scale * 26)))

    origin_x, origin_y = 30 + margin * scale, 60 + margin * scale
    draw.rectangle(
        [origin_x, origin_y, origin_x + length * scale, origin_y + width * scale],
        outline=(31, 41, 55),
        width=3,
    )
    for placement in sheet["placements"]:
        x = origin_x + float(placement["x_mm"]) * scale
        y = origin_y + float(placement["y_mm"]) * scale
        w = float(placement["length_mm"]) * scale
        h = float(placement["width_mm"]) * scale
        draw.rectangle([x, y, x + w, y + h], fill=(226, 232, 240), outline=(51, 65, 85), width=2)
        text = f"{placement['part_id']}-{placement['instance']}"
        if w > 34 and h > 16:
            fitted = _fit(draw, text, max(10, int(scale * 22)), int(w) - 6)
            draw.text((x + 3, y + 3), text, fill=(17, 24, 39), font=fitted)
    utilisation = _utilization(sheet)
    heading = title or f"{sheet['sheet_id']}  {sheet['material_name']}  {length:g}×{width:g} mm"
    draw.text((30, 14), heading, fill=(17, 24, 39), font=font(24, bold=True))
    draw.text((30, 14 + 34), f"板材利用率 {utilisation:.1%}（排版示意）", fill=(71, 85, 105), font=font(18))
    return png_bytes(image)


def _utilization(sheet: Mapping[str, Any]) -> float:
    sheet_area = float(sheet["length_mm"]) * float(sheet["width_mm"])
    used = sum(float(p["length_mm"]) * float(p["width_mm"]) for p in sheet["placements"])
    return used / sheet_area if sheet_area else 0.0


def thumbnail(png: bytes, *, width: int = THUMBNAIL_WIDTH) -> bytes:
    image = Image.open(io.BytesIO(png))
    ratio = width / image.width
    resized = image.resize((width, max(1, int(image.height * ratio))), Image.LANCZOS)
    return png_bytes(resized)


def grid_image(images: list[tuple[bytes, str]], *, columns: int = 2, cell_width: int = 760, gap: int = 18) -> bytes:
    """把若干张图片按网格拼成一张，用于 Word 里的零件示意图页。"""
    if not images:
        raise ValueError("没有可拼的图片")
    tiles = []
    for payload, caption in images:
        image = Image.open(io.BytesIO(payload)).convert("RGB")
        ratio = cell_width / image.width
        tiles.append((image.resize((cell_width, max(1, int(image.height * ratio))), Image.LANCZOS), caption))
    rows = (len(tiles) + columns - 1) // columns
    cell_height = max(tile.height for tile, _ in tiles) + 40
    canvas = Image.new("RGB", (columns * cell_width + (columns + 1) * gap, rows * cell_height + (rows + 1) * gap), "white")
    draw = ImageDraw.Draw(canvas)
    for index, (tile, caption) in enumerate(tiles):
        row, column = divmod(index, columns)
        x = gap + column * (cell_width + gap)
        y = gap + row * (cell_height + gap)
        canvas.paste(tile, (x, y))
        draw.text((x + 6, y + tile.height + 6), caption, fill=(17, 24, 39), font=font(20))
    return png_bytes(canvas)
