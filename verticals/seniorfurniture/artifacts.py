"""养老家具交付产物：部件级下料清单 CSV。"""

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
            "部件编号",
            "部件",
            "用途",
            "材料编号",
            "类型",
            "板厚(mm)",
            "长(mm)",
            "宽(mm)",
            "片数",
            "面积(m²)",
            "每米重(kg/m)",
            "封边(m)",
            "外露",
        ]
    )
    for item in items:
        for part in item.parts:
            material = item.material_of(part.material_id)
            writer.writerow(
                [
                    item.id,
                    item.name,
                    CATEGORY_SPEC[item.category]["label"],
                    part.id,
                    part.key,
                    part.role,
                    part.material_id,
                    part.kind,
                    f"{material.thickness:g}" if material is not None else "",
                    f"{part.length:.1f}",
                    f"{part.width:.1f}",
                    part.quantity,
                    f"{part.area_m2:.4f}",
                    f"{part.mass_per_m:.3f}" if part.mass_per_m else "",
                    f"{part.edge_band_length_mm / 1000.0:.3f}",
                    "是" if part.exposed else "否",
                ]
            )
    return buffer.getvalue()
