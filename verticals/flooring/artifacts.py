"""地板/木饰面交付产物：单件下料与工艺清单 CSV。"""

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
            "拼花",
            "材料编号",
            "基材",
            "板厚(mm)",
            "表面",
            "耐磨等级",
            "耐磨层(mm)",
            "含水率(%)",
            "数量",
            "铺装面积(m²)",
            "单片长(mm)",
            "单片宽(mm)",
            "净片数",
            "订货片数",
            "损耗率",
            "开料(m)",
            "开槽(m)",
            "封边(m)",
            "UV(m²)",
            "倒角(m)",
            "重量(kg)",
            "部件数",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                CATEGORY_SPEC[item.category]["label"],
                item.pattern,
                item.material.id,
                item.material.kind,
                f"{item.thickness:g}",
                item.surface,
                item.material.wear_class,
                f"{item.material.wear_layer_mm:g}",
                f"{item.material.moisture_pct:.1f}",
                item.quantity,
                f"{item.coverage_m2:.3f}",
                f"{item.plank_length:.0f}",
                f"{item.plank_width:.0f}",
                item.pieces,
                item.order_pieces,
                f"{item.waste_rate:.3f}",
                f"{item.cut_length_mm / 1000.0:.3f}",
                f"{item.groove_length_mm / 1000.0:.3f}",
                f"{item.edge_band_length_mm / 1000.0:.3f}",
                f"{item.uv_area_m2:.3f}",
                f"{item.chamfer_length_mm / 1000.0:.3f}",
                f"{item.weight_kg:.3f}",
                len(item.parts),
            ]
        )
    return buffer.getvalue()
