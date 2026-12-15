"""光伏支架切割清单：型材切割行、钢板切割行与连接件（螺栓）行。"""

from __future__ import annotations

import csv
import io
from typing import Sequence

from .model import CATEGORY_SPEC, Item, section_of


def _spec(part) -> str:
    if part.is_plate:
        return f"钢板 {part.length:g}×{part.width:g}×{part.thickness:g}"
    section = section_of(part.section)
    return f"{section.key} {section.shape} {section.height:g}×{section.width:g}×{section.thickness:g}"


def render_cutlist_csv(items: Sequence[Item]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "单件编号",
            "名称",
            "品类",
            "部件编号",
            "类型",
            "规格",
            "材质",
            "板厚(mm)",
            "长度(mm)",
            "宽度(mm)",
            "数量",
            "用途",
            "单件重量(kg)",
            "镀锌面积(m²)",
            "孔数",
            "备注",
        ]
    )
    for item in items:
        label = CATEGORY_SPEC[item.category]["label"]
        for part in item.parts:
            writer.writerow(
                [
                    item.id,
                    item.name,
                    label,
                    part.id,
                    "型材" if not part.is_plate else "钢板",
                    _spec(part),
                    part.section if part.section else item.material.kind,
                    f"{part.thickness:g}",
                    f"{part.length:g}",
                    f"{part.width:g}",
                    part.quantity * item.quantity,
                    part.role,
                    f"{part.weight_kg:.3f}",
                    f"{part.surface_m2 * part.quantity * item.quantity:.4f}" if part.is_steel else "0",
                    len(part.holes),
                    "型钢按长度切割" if not part.is_plate else ("折弯" if part.bend_count else "激光切割"),
                ]
            )
        bolt_sets = item.bolt_count * item.quantity
        if bolt_sets:
            writer.writerow(
                [
                    item.id,
                    item.name,
                    label,
                    f"{item.id}-BOLT",
                    "连接件",
                    f"M{item.bolt_diameter:g} 螺栓",
                    item.material.kind,
                    f"{item.material.thickness:g}",
                    "",
                    "",
                    bolt_sets,
                    "节点连接",
                    "",
                    "",
                    bolt_sets,
                    f"连接板 {item.connector_holes} 孔/节点，孔边距 {item.hole_edge:g} mm，孔间距 {item.hole_pitch:g} mm",
                ]
            )
    return buffer.getvalue()
