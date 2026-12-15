"""医疗家具交付产物：下料与孔位清单 CSV。"""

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
            "柜体材料",
            "柜体板厚(mm)",
            "台面材料",
            "宽(mm)",
            "高(mm)",
            "深(mm)",
            "部件种数",
            "板面积(m²)",
            "不锈钢面积(m²)",
            "不锈钢重(kg)",
            "人造石面积(m²)",
            "铝型材(m)",
            "单重(kg)",
            "封边(m)",
            "折弯(m)",
            "焊接(m)",
            "孔数",
            "层板数",
            "层板承载(kg)",
            "整柜承载(kg)",
            "台面承载(kg/m²)",
            "门高(mm)",
            "铰链数",
            "门缝(mm)",
            "抽屉缝(mm)",
            "圆角(mm)",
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
                item.body.id,
                f"{item.body.thickness:g}",
                item.worktop.id if item.worktop is not None else "",
                f"{item.width:.1f}",
                f"{item.height:.1f}",
                f"{item.depth:.1f}",
                len(item.parts),
                f"{item.board_area_m2:.4f}",
                f"{item.steel_area_m2:.4f}",
                f"{item.steel_weight_kg:.3f}",
                f"{item.stone_area_m2:.4f}",
                f"{item.aluminum_length_m:.3f}",
                f"{item.weight_kg:.3f}",
                f"{item.edge_band_length_mm / 1000.0:.3f}",
                f"{item.bend_length_mm / 1000.0:.3f}",
                f"{item.weld_length_mm / 1000.0:.3f}",
                item.hole_count,
                item.shelf_count,
                f"{item.shelf_capacity_kg:.1f}",
                f"{item.cabinet_capacity_kg:.1f}",
                f"{item.worktop_capacity_kg_m2:.1f}",
                f"{item.door_height_mm:.1f}",
                item.hinge_count,
                f"{item.door_gap:g}",
                f"{item.drawer_gap:g}",
                f"{item.corner_radius:g}",
            ]
        )
    return buffer.getvalue()
