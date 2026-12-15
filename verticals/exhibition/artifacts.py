"""展陈/展台交付产物：单件下料与拆装清单 CSV。"""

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
            "结构",
            "数量",
            "宽(mm)",
            "高(mm)",
            "深(mm)",
            "型材系列",
            "连接方式",
            "复用次数",
            "模块上限(mm)",
            "模块数",
            "板材面积(m²)",
            "亚克力面积(m²)",
            "型材(m)",
            "喷绘面积(m²)",
            "LED(颗)",
            "连接件(件)",
            "自重(kg)",
            "配重(kg)",
            "总重(kg)",
            "功率(W)",
            "挠度(mm)",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                CATEGORY_SPEC[item.category]["label"],
                item.structure,
                item.quantity,
                f"{item.width:.1f}",
                f"{item.height:.1f}",
                f"{item.depth:.1f}",
                item.frame_series,
                item.connection,
                item.reuse_cycles,
                f"{item.module_max_mm:.1f}",
                item.module_count,
                f"{item.wood_area_m2:.4f}",
                f"{item.acrylic_area_m2:.4f}",
                f"{item.aluminum_length_m:.3f}",
                f"{item.print_area_m2:.4f}",
                item.led_count,
                item.connector_count,
                f"{item.self_weight_kg:.3f}",
                f"{item.ballast_kg:.3f}",
                f"{item.total_weight_kg:.3f}",
                f"{item.power_w:.2f}",
                f"{item.deflection_mm:.3f}",
            ]
        )
    return buffer.getvalue()
