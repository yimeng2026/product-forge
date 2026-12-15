"""电气成套/配电柜交付产物：柜体下料与元件清单 CSV。"""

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
            "材料编号",
            "牌号",
            "板厚(mm)",
            "表面处理",
            "防护等级",
            "额定电压(V)",
            "数量",
            "部件数",
            "宽(mm)",
            "高(mm)",
            "深(mm)",
            "展开面积(m²)",
            "板重(kg)",
            "总重(kg)",
            "折弯(m)",
            "焊接(m)",
            "元件数",
            "热负荷(W)",
            "铜排(mm²)",
            "铜排重(kg)",
            "电流密度(A/mm²)",
            "温升(K)",
            "线缆(m)",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                CATEGORY_SPEC[item.category]["label"],
                item.structure,
                item.material.id,
                item.material.kind,
                f"{item.thickness:g}",
                item.finish,
                item.ip_rating,
                f"{item.voltage:g}",
                item.quantity,
                len(item.parts),
                f"{item.width:.1f}",
                f"{item.height:.1f}",
                f"{item.depth:.1f}",
                f"{item.flat_area_m2:.4f}",
                f"{item.panel_weight_kg:.3f}",
                f"{item.weight_kg:.3f}",
                f"{item.bend_length_mm / 1000.0:.3f}",
                f"{item.weld_length_mm / 1000.0:.3f}",
                item.component_count,
                f"{item.heat_load_w:.1f}",
                f"{item.busbar.area_mm2:.1f}",
                f"{item.busbar.weight_kg:.3f}",
                f"{item.busbar.current_density:.3f}",
                f"{item.busbar.temp_rise_k:.2f}",
                f"{item.cable.length_m:.2f}",
            ]
        )
    return buffer.getvalue()
