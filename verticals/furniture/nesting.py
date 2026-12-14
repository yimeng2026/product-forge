"""家具排版：把板件按数量展开，交给平台排版器。"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from core.geometry import GuillotineNester, NestOptions, NestPart, NestResult, SheetSpec

from .model import Material, Panel

NESTING_CONTRACT = "nesting.furniture@1.0.0"


def nest_panels(
    panels: Sequence[Panel], materials: Mapping[str, Material], kerf: float, trim: float
) -> NestResult:
    parts: list[NestPart] = []
    used: set[str] = set()
    for panel in panels:
        used.add(panel.material_id)
        for instance in range(1, panel.qty + 1):
            parts.append(
                NestPart(
                    id=panel.id,
                    instance=instance,
                    length=panel.length,
                    width=panel.width,
                    rotatable=not panel.grain_aligned,
                    material=panel.material_id,
                )
            )
    sheets = [
        SheetSpec(material=material.id, length=material.sheet_length, width=material.sheet_width)
        for material in materials.values()
        if material.id in used
    ]
    return GuillotineNester().nest(parts, sheets, NestOptions(kerf=kerf, trim=trim))


def nesting_to_dict(result: NestResult, materials: Mapping[str, Material], panels: Sequence[Panel]) -> dict[str, Any]:
    names = {panel.id: panel.name for panel in panels}
    aligned = {panel.id: panel.grain_aligned for panel in panels}
    sheets = []
    for layout in result.sheets:
        material = materials[layout.spec.material]
        sheets.append(
            {
                "sheet_id": f"S{layout.index + 1}",
                "material_id": material.id,
                "material_name": material.name,
                "length_mm": layout.spec.length,
                "width_mm": layout.spec.width,
                "grain": material.grain,
                "strips": [
                    {"y_mm": strip.y, "width_mm": strip.width, "x_start_mm": strip.x_start, "x_end_mm": strip.x_end}
                    for strip in layout.strips
                ],
                "placements": [
                    {
                        "part_id": placement.part_id,
                        "part_name": names[placement.part_id],
                        "instance": placement.instance,
                        "strip": placement.strip,
                        "x_mm": placement.x,
                        "y_mm": placement.y,
                        "length_mm": placement.length,
                        "width_mm": placement.width,
                        "rotated": placement.rotated,
                        "grain_aligned": aligned[placement.part_id],
                    }
                    for placement in layout.placements
                ],
            }
        )
    return {
        "contract": NESTING_CONTRACT,
        "kerf_mm": result.kerf,
        "trim_mm": result.trim,
        "sheets": sheets,
        "unplaced": [
            {
                "part_id": part.id,
                "instance": part.instance,
                "material_id": part.material,
                "length_mm": part.length,
                "width_mm": part.width,
            }
            for part in result.unplaced
        ],
        "totals": {
            "sheets": len(sheets),
            "placements": sum(len(sheet["placements"]) for sheet in sheets),
        },
    }
