"""包装/纸箱交付产物：展开清单 CSV。"""

from __future__ import annotations

import csv
import io
from typing import Sequence

from .model import Item


def render_cutlist_csv(items: Sequence[Item]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "单件编号", "名称", "品类", "材料编号", "类型", "楞型", "克重(g/m²)", "厚度(mm)", "数量",
            "展开长(mm)", "展开宽(mm)", "展开面积(m²)", "压痕数", "压痕长(mm)", "刀线长(mm)",
            "粘口(mm)", "印刷色数", "印刷面积(m²)", "单重(kg)", "承重(kg)",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                item.label,
                item.material.id,
                item.material.kind,
                item.material.flute or "—",
                f"{item.material.grammage:g}",
                f"{item.material.thickness:g}",
                item.quantity,
                f"{item.blank_width:.1f}",
                f"{item.blank_height:.1f}",
                f"{item.blank_area_m2:.4f}",
                len(item.creases),
                f"{item.crease_length_mm:.0f}",
                f"{item.die_length_mm:.0f}",
                f"{item.glue_tab:.0f}",
                item.print_colors,
                f"{item.print_area_m2:.4f}",
                f"{item.weight_kg:.4f}",
                f"{item.load_capacity_kg():.1f}",
            ]
        )
    return buffer.getvalue()
