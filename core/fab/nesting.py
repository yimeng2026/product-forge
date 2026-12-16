"""通用的矩形排版：把零件排到标准板材上，并给出可渲染的排版数据。

复用 core.geometry 的断头锯排版器；这里只负责把零件清单转成排版输入、
把结果转成报告与图片共用的字典。家具垂直有自己的版本，行为不变。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from core.geometry import GuillotineNester, NestOptions, NestPart, NestResult, SheetSpec


@dataclass(frozen=True)
class NestItem:
    part_id: str
    instance: int
    length: float  # 展开后的长边（沿板材长度方向）
    width: float
    material: str
    name: str = ""
    rotatable: bool = True


def nest(
    items: Sequence[NestItem],
    sheets: Mapping[str, tuple[float, float]],
    *,
    kerf: float,
    trim: float,
) -> NestResult:
    parts = [
        NestPart(id=item.part_id, instance=item.instance, length=item.length, width=item.width, rotatable=item.rotatable, material=item.material)
        for item in items
    ]
    specs = [SheetSpec(material=material, length=size[0], width=size[1]) for material, size in sorted(sheets.items())]
    return GuillotineNester().nest(parts, specs, NestOptions(kerf=kerf, trim=trim))


def sheet_counts(nesting: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sheet in nesting["sheets"]:
        counts[sheet["material_id"]] = counts.get(sheet["material_id"], 0) + 1
    return counts


def contract_dict(
    result: NestResult,
    items: Sequence[NestItem],
    material_names: Mapping[str, str],
    contract: str,
) -> dict[str, Any]:
    """to_dict 的交付视图：把 kerf_mm 改名为 spacing_mm，并保证 contract 在最前。"""
    data = to_dict(result, items, material_names, contract=contract)
    data["spacing_mm"] = data.pop("kerf_mm")
    return {"contract": contract, **data}


def to_dict(
    result: NestResult,
    items: Sequence[NestItem],
    material_names: Mapping[str, str],
    *,
    contract: str,
) -> dict[str, Any]:
    names = {item.part_id: item.name or item.part_id for item in items}
    sheets = []
    for layout in result.sheets:
        sheets.append(
            {
                "sheet_id": f"S{layout.index + 1}",
                "material_id": layout.spec.material,
                "material_name": material_names.get(layout.spec.material, layout.spec.material),
                "length_mm": layout.spec.length,
                "width_mm": layout.spec.width,
                "placements": [
                    {
                        "part_id": placement.part_id,
                        "part_name": names.get(placement.part_id, placement.part_id),
                        "instance": placement.instance,
                        "x_mm": placement.x,
                        "y_mm": placement.y,
                        "length_mm": placement.length,
                        "width_mm": placement.width,
                        "rotated": placement.rotated,
                    }
                    for placement in layout.placements
                ],
            }
        )
    return {
        "contract": contract,
        "kerf_mm": result.kerf,
        "trim_mm": result.trim,
        "sheets": sheets,
        "unplaced": [
            {"part_id": part.id, "instance": part.instance, "material_id": part.material, "length_mm": part.length, "width_mm": part.width}
            for part in result.unplaced
        ],
        "totals": {"sheets": len(sheets), "placements": sum(len(sheet["placements"]) for sheet in sheets)},
    }
