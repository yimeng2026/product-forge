"""钣金交付产物：切割清单 CSV（排版 SVG 用 core 的通用渲染）。"""

from __future__ import annotations

import csv
import io
from typing import Sequence

from core.fab.svg import render_nesting_svg

from .model import Part

__all__ = ["render_cutlist_csv", "render_nesting_svg"]


def render_cutlist_csv(parts: Sequence[Part]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "零件编号",
            "名称",
            "品类",
            "材料编号",
            "牌号",
            "板厚(mm)",
            "数量",
            "展开长(mm)",
            "展开宽(mm)",
            "折弯线数",
            "焊接长度(mm)",
            "表面处理",
            "单件重量(kg)",
        ]
    )
    for part in parts:
        writer.writerow(
            [
                part.id,
                part.name,
                part.category,
                part.material.id,
                part.material.grade,
                f"{part.thickness:g}",
                part.quantity,
                f"{part.flat_width:.1f}",
                f"{part.flat_height:.1f}",
                part.bend_line_count,
                f"{part.weld_length_mm:.1f}",
                part.finish,
                f"{part.weight_kg:.3f}",
            ]
        )
    return buffer.getvalue()
