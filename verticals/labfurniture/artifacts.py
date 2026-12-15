"""实验室家具交付产物：台面/柜体下料与排风清单 CSV。"""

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
            "台面",
            "台面厚(mm)",
            "柜体",
            "柜体厚(mm)",
            "介质",
            "载荷(kg/m²)",
            "数量",
            "部件数",
            "宽(mm)",
            "高(mm)",
            "深(mm)",
            "台面面积(m²)",
            "柜体面积(m²)",
            "封边(m)",
            "焊接(m)",
            "水电孔",
            "水槽(mm)",
            "面风速(m/s)",
            "管径(mm)",
            "管内风速(m/s)",
            "层板",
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
                item.worktop_kind,
                f"{item.worktop_thickness:g}",
                item.body_kind,
                f"{item.body_thickness:g}",
                item.medium,
                f"{item.load_kg_m2:g}",
                item.quantity,
                len(item.parts),
                f"{item.width:.1f}",
                f"{item.height:.1f}",
                f"{item.depth:.1f}",
                f"{item.worktop_area_m2:.4f}",
                f"{item.body_area_m2:.4f}",
                f"{item.edge_length_mm / 1000.0:.3f}",
                f"{item.weld_length_mm / 1000.0:.3f}",
                item.utility_count,
                f"{item.sink.width:.0f}×{item.sink.height:.0f}" if item.sink else "—",
                f"{item.face_velocity:.3f}" if item.airflow else "—",
                f"{item.airflow.duct_diameter:.1f}" if item.airflow else "—",
                f"{item.duct_velocity:.2f}" if item.airflow else "—",
                item.shelf_layers,
                f"{item.weight_kg:.3f}",
            ]
        )
    return buffer.getvalue()
