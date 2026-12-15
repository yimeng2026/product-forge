"""办公家具交付产物：单件下料与五金清单 CSV。"""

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
            "类型",
            "厚度(mm)",
            "表面",
            "防火等级",
            "数量",
            "宽(mm)",
            "深(mm)",
            "高(mm)",
            "板材面积(m²)",
            "钢件面积(m²)",
            "钢件重量(kg)",
            "布艺面积(m²)",
            "铝型材(m)",
            "总重(kg)",
            "部件数",
            "孔数",
            "层板数",
            "单层承载(kg)",
            "整柜承载(kg)",
            "铰链",
            "滑轨",
            "锁具",
            "走线盒",
            "封边(m)",
            "折弯(m)",
        ]
    )
    for item in items:
        hardware = item.hardware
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
                item.fire_rating,
                item.quantity,
                f"{item.width:.1f}",
                f"{item.depth:.1f}",
                f"{item.height:.1f}",
                f"{item.board_area_m2:.4f}",
                f"{item.steel_area_m2:.4f}",
                f"{item.steel_weight_kg:.3f}",
                f"{item.fabric_area_m2:.4f}",
                f"{item.aluminum_length_m:.3f}",
                f"{item.weight_kg:.3f}",
                len(item.parts),
                item.hole_count,
                item.shelf_count,
                f"{item.shelf_capacity_kg:.1f}",
                f"{item.cabinet_capacity_kg:.1f}",
                hardware["hinge"],
                hardware["slide"],
                hardware["lock"],
                hardware["cable_box"],
                f"{item.edge_band_length_mm / 1000.0:.3f}",
                f"{item.bend_length_mm / 1000.0:.3f}",
            ]
        )
    return buffer.getvalue()
