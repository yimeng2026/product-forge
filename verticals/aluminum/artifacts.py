"""铝型材/门窗交付产物：型材切割行 + 玻璃行 + 窗台板行的下料清单 CSV。"""

from __future__ import annotations

import csv
import io
from typing import Sequence

from .model import Item

HEADERS = [
    "行类型",
    "单件编号",
    "名称",
    "用途",
    "型材系列",
    "合金",
    "壁厚(mm)",
    "长度(mm)",
    "角度(°)",
    "数量",
    "每米重量(kg/m)",
    "总长(m)",
    "重量(kg)",
    "玻璃规格",
    "玻璃类型",
    "宽(mm)",
    "高(mm)",
    "面积(m²)",
    "材料编号",
]


def render_cutlist_csv(items: Sequence[Item]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADERS)
    for item in items:
        for cut in item.profile_cuts:
            writer.writerow(
                [
                    "型材",
                    item.id,
                    item.name,
                    cut.purpose,
                    cut.series,
                    item.profile.alloy,
                    f"{cut.wall_thickness:g}",
                    f"{cut.length:.2f}",
                    cut.angle,
                    cut.quantity,
                    f"{cut.weight_per_m:.3f}",
                    f"{cut.total_length_m:.3f}",
                    f"{cut.weight_kg:.3f}",
                    "",
                    "",
                    "",
                    "",
                    "",
                    cut.material_id,
                ]
            )
        for pane in item.panes:
            writer.writerow(
                [
                    "玻璃",
                    item.id,
                    item.name,
                    pane.role,
                    "",
                    "",
                    "",
                    "",
                    "",
                    pane.quantity,
                    "",
                    "",
                    "",
                    pane.build,
                    pane.glass_type,
                    f"{pane.width:.1f}",
                    f"{pane.height:.1f}",
                    f"{pane.area_m2:.4f}",
                    pane.material_id,
                ]
            )
        for panel in item.panels:
            writer.writerow(
                [
                    "板材",
                    item.id,
                    item.name,
                    panel.role,
                    "",
                    "",
                    "",
                    f"{panel.length:.1f}",
                    90,
                    panel.quantity,
                    "",
                    "",
                    "",
                    "",
                    "",
                    f"{panel.width:.1f}",
                    "",
                    f"{panel.area_m2:.4f}",
                    panel.material_id,
                ]
            )
    return buffer.getvalue()
