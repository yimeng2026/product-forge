"""标识/亚克力交付产物：切割清单 CSV。"""

from __future__ import annotations

import csv
import io
from typing import Sequence

from .model import Item


def render_cutlist_csv(items: Sequence[Item]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["单件编号", "名称", "品类", "材料编号", "类型", "厚度(mm)", "数量", "展开长(mm)", "展开宽(mm)", "字高(mm)", "笔画(mm)", "雕刻深(mm)", "孔数", "LED", "粘接(mm)", "单重(kg)"]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                item.category,
                item.material.id,
                item.material.kind,
                f"{item.material.thickness:g}",
                item.quantity,
                f"{item.flat_width:.1f}",
                f"{item.flat_height:.1f}",
                f"{item.text_height:.0f}",
                f"{item.stroke_width:.1f}",
                f"{item.engrave_depth:.1f}",
                len(item.holes),
                item.led.count if item.led else 0,
                f"{item.glue_length_mm:.0f}",
                f"{item.weight_kg:.3f}",
            ]
        )
    return buffer.getvalue()
