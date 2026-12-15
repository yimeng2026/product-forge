"""木门/定制门交付产物：下料清单 CSV。"""

from __future__ import annotations

import csv
import io
from typing import Sequence

from .model import CATEGORY_SPEC, Item


def render_cutlist_csv(items: Sequence[Item]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "单件编号",
            "名称",
            "品类",
            "材料编号",
            "类型",
            "门厚(mm)",
            "数量",
            "部件数",
            "洞口宽(mm)",
            "洞口高(mm)",
            "展开面积(m²)",
            "封边(m)",
            "封边条(mm)",
            "五金套数",
            "门板重(kg)",
            "总重(kg)",
            "玻璃(mm)",
            "芯材",
            "百叶",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                CATEGORY_SPEC[item.category]["label"],
                item.material.id,
                item.material.kind,
                f"{item.thickness:g}",
                item.quantity,
                len(item.parts),
                f"{item.width:.1f}",
                f"{item.height:.1f}",
                f"{item.flat_area_m2:.4f}",
                f"{item.edge_length_mm / 1000.0:.3f}",
                f"{item.edge_band:g}",
                item.hardware_sets,
                f"{item.panel_weight_kg:.3f}",
                f"{item.weight_kg:.3f}",
                f"{item.glass.thickness:g}" if item.glass else "—",
                item.core.kind if item.core else "—",
                item.louver.slat_count if item.louver else "—",
            ]
        )
    return buffer.getvalue()
