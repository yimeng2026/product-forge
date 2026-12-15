"""金属吊顶/墙面交付产物：下料清单 CSV。"""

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
            "板厚(mm)",
            "数量",
            "展开长(mm)",
            "展开宽(mm)",
            "展开面积(m²)",
            "折边数",
            "折边(m)",
            "孔数",
            "涂层",
            "涂层面积(m²)",
            "龙骨间距(mm)",
            "焊接(m)",
            "单重(kg)",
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
                f"{item.flat_width:.1f}",
                f"{item.flat_height:.1f}",
                f"{item.flat_area_m2:.4f}",
                len(item.bends),
                f"{item.bend_length_mm / 1000.0:.3f}",
                len(item.holes),
                item.coating,
                f"{item.coating_area_m2:.4f}",
                f"{item.keel_spacing:g}",
                f"{item.weld_length_mm / 1000.0:.3f}",
                f"{item.weight_kg:.3f}",
            ]
        )
    return buffer.getvalue()
