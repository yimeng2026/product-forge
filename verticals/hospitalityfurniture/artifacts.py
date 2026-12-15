"""酒店家具交付产物：多材料下料与饰面清单 CSV。"""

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
            "柜体",
            "柜体厚(mm)",
            "门板",
            "门板厚(mm)",
            "台面",
            "台面厚(mm)",
            "饰面厚(mm)",
            "数量",
            "部件数",
            "宽(mm)",
            "高(mm)",
            "深(mm)",
            "板材面积(m²)",
            "人造石面积(m²)",
            "饰面面积(m²)",
            "玻璃面积(m²)",
            "封边(m)",
            "耐磨(转)",
            "耐污",
            "离地(mm)",
            "防潮",
            "铰链/需求",
            "滑轨(mm)",
            "行李架承载(kg)",
            "盆孔边距(mm)",
            "盆孔占比",
            "单重(kg)",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item.id,
                item.name,
                CATEGORY_SPEC[item.category]["label"],
                item.structure,
                item.body.kind,
                f"{item.body.thickness:g}",
                item.door.kind,
                f"{item.door.thickness:g}",
                item.top.kind if item.top else "—",
                f"{item.top.thickness:g}" if item.top else "—",
                f"{item.veneer.thickness:g}",
                item.quantity,
                len(item.parts),
                f"{item.width:.1f}",
                f"{item.height:.1f}",
                f"{item.depth:.1f}",
                f"{item.board_area_m2:.4f}",
                f"{item.solid_surface_area_m2:.4f}",
                f"{item.veneer_area_m2:.4f}",
                f"{item.glass_area_m2:.4f}",
                f"{item.edge_length_mm / 1000.0:.3f}",
                item.abrasion_cycles,
                item.stain_grade,
                f"{item.ground_clearance:g}",
                item.moisture_class,
                f"{item.hinge_count}/{item.required_hinge_count}",
                f"{item.slide_length:g}" if item.drawer_count else "—",
                f"{item.rack.capacity_kg:.1f}" if item.rack else "—",
                f"{item.basin_margin_mm:.0f}" if item.basin else "—",
                f"{item.basin_area_ratio:.1%}" if item.basin else "—",
                f"{item.weight_kg:.3f}",
            ]
        )
    return buffer.getvalue()
