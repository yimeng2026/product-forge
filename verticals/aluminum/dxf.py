"""铝型材/门窗单件 DXF：图层 CUT / HOLES / LABEL。

型材不进 DXF（进切割清单）。每个玻璃件与窗台板画一个 CUT 轮廓，排水孔与五金孔画在
HOLES 层，LABEL 层写编号、玻璃规格与尺寸。
"""

from __future__ import annotations

from core.fab.dxf import DxfDocument, circle, polyline, text

from .model import Item, Panel, Pane

MEDIA_TYPE = "image/vnd.dxf"

LAYER_CUT = "CUT"
LAYER_HOLES = "HOLES"
LAYER_LABEL = "LABEL"

PART_GAP = 80.0


def part_layout(item: Item, gap: float = PART_GAP) -> tuple[list[tuple[object, float, float, float, float]], float, float]:
    """把玻璃与窗台板按一排展开，返回 (件, x, y, 长, 宽)。"""
    placed: list[tuple[object, float, float, float, float]] = []
    x = 0.0
    height = 0.0
    for pane in item.panes:
        placed.append((pane, x, 0.0, pane.width, pane.height))
        x += pane.width + gap
        height = max(height, pane.height)
    for panel in item.panels:
        placed.append((panel, x, 0.0, panel.length, panel.width))
        x += panel.length + gap
        height = max(height, panel.width)
    width = x - gap if placed else 0.0
    return placed, width, height


def _label(part: Pane | Panel) -> str:
    if isinstance(part, Pane):
        return f"{part.id} {part.build} {part.width:.0f}x{part.height:.0f}"
    return f"{part.id} {part.role} {part.length:.0f}x{part.width:.0f}"


def render_item_dxf(item: Item) -> str:
    placed, width, height = part_layout(item)
    document = DxfDocument(
        comment=(
            f"product-forge aluminum | {item.id} {item.name} | {item.category} | {item.profile.series} series "
            f"t={item.profile.wall_thickness:g} | glass {item.glass.build if item.glass else '-'} | units: mm"
        ),
        extent=(width, max(height, 1.0)),
    )
    document.add_layer(LAYER_CUT, 7)
    document.add_layer(LAYER_HOLES, 3)
    document.add_layer(LAYER_LABEL, 2)

    for part, dx, dy, length, part_width in placed:
        document.add(
            polyline(LAYER_CUT, [(dx, dy), (dx + length, dy), (dx + length, dy + part_width), (dx, dy + part_width)]),
            LAYER_CUT,
        )
        part_id = part.id  # type: ignore[attr-defined]
        for hole in item.holes:
            if hole.part_id == part_id:
                document.add(circle(LAYER_HOLES, (dx + hole.x, dy + hole.y), hole.radius), LAYER_HOLES)
        document.add(text(LAYER_LABEL, (dx + 8, dy + part_width - 16), _label(part), 8), LAYER_LABEL)
        document.add(
            text(LAYER_LABEL, (dx + 8, dy + 8), f"{length:.0f} x {part_width:.0f}", 6),
            LAYER_LABEL,
        )

    document.add(text(LAYER_LABEL, (6, height + 42), f"{item.id} {item.name}", 12), LAYER_LABEL)
    document.add(
        text(
            LAYER_LABEL,
            (6, height + 26),
            f"{item.profile.series} series {item.profile.alloy} t{item.profile.wall_thickness:g} "
            f"W{item.width:.0f}xH{item.height:.0f} panes {item.pane_count}",
            7,
        ),
        LAYER_LABEL,
    )
    document.add(text(LAYER_LABEL, (6, 4), "UNITS: mm  GLASS/SILL ONLY", 5), LAYER_LABEL)
    return document.render()
