"""DXF 导出：每张大板一个 R12 DXF，毫米单位，轮廓与孔位分层。

格式：AutoCAD R12（AC1009）ASCII DXF，只用 POLYLINE、CIRCLE、TEXT 三种图元，
行尾为 CRLF，内容纯 ASCII。R12 没有标准单位字段，坐标按毫米写出，并在文件头
用 999 注释和 $INSUNITS=4 声明；不识别 $INSUNITS 的软件会忽略它。

视图：板件正面朝上的俯视图，方向与排版图 SVG 一致（SVG 里靠上的条在 DXF 里也靠上），
原点在 DXF 的左下角，Y 向上。

图层：
- SHEET        大板外轮廓
- CUT_OUTLINE  板件轮廓，贯穿切割
- DRILL_THRU_D{孔径}                    通孔
- DRILL_TOP_D{孔径}_DEPTH{深度}         盲孔，从上钻（板件正面）
- DRILL_BOTTOM_D{孔径}_DEPTH{深度}      盲孔，从下钻（板件背面）
- LABEL        板件编号文字

孔位坐标按板件自身的 (u, v) 映射到板件矩形上：未旋转时 u 沿大板长度方向、v 沿宽度
方向；旋转件 v 沿长度方向、u 沿宽度方向。排上板材后 (u, v) 如果落在背面视图里
（未旋转的正面视图板件、旋转的背面视图板件），这里沿 v 方向翻转，保证 DXF 画的
确实是正面朝上的那一面。
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from .model import Hole, Panel

MEDIA_TYPE = "image/vnd.dxf"
LAYER_SHEET = "SHEET"
LAYER_OUTLINE = "CUT_OUTLINE"
LAYER_LABEL = "LABEL"

_MAX_LAYER_NAME = 31  # R12 图层名上限
_COLOR_SHEET = 8
_COLOR_OUTLINE = 1
_COLOR_LABEL = 7
_COLOR_TOP = 3
_COLOR_BOTTOM = 5
_LABEL_HEIGHT = 20.0
_LABEL_MARGIN = 10.0
_LABEL_CHAR_WIDTH = 0.7  # txt 字体的字宽约为字高的 0.7 倍


def _num(value: float, digits: int = 4) -> str:
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _layer_num(value: float) -> str:
    return _num(value, 3).replace(".", "_").replace("-", "_")


def _pairs(*items: tuple[int, Any]) -> list[str]:
    lines: list[str] = []
    for code, value in items:
        lines.append(f"{code:>3}")
        lines.append(str(value))
    return lines


def _closed_polyline(layer: str, points: Iterable[tuple[float, float]]) -> list[str]:
    lines = _pairs((0, "POLYLINE"), (8, layer), (66, 1), (10, "0.0"), (20, "0.0"), (30, "0.0"), (70, 1))
    for x, y in points:
        lines += _pairs((0, "VERTEX"), (8, layer), (10, _num(x)), (20, _num(y)), (30, "0.0"), (70, 0))
    lines += _pairs((0, "SEQEND"), (8, layer))
    return lines


def hole_layer(hole: Hole) -> str:
    """孔所在的图层：图层名写明钻孔面、孔径与深度。"""
    diameter = _layer_num(hole.diameter)
    if hole.through:
        name = f"DRILL_THRU_D{diameter}"
    else:
        side = "TOP" if hole.face == "front" else "BOTTOM"
        name = f"DRILL_{side}_D{diameter}_DEPTH{_layer_num(hole.depth)}"
    if len(name) > _MAX_LAYER_NAME:
        raise ValueError(f"图层名 {name!r} 超过 R12 的 {_MAX_LAYER_NAME} 字符上限")
    return name


def hole_position(placement: Mapping[str, Any], panel: Panel, hole: Hole, sheet_width: float) -> tuple[float, float]:
    """孔心在大板上的 DXF 坐标（正面朝上的视图）。

    排上板材后 (u, v) 是背面视图时沿 v 方向翻转：未旋转的正面视图板件、旋转的背面视图板件。
    """
    if placement["rotated"]:
        dx, dy = hole.v, hole.u
        if panel.hole_view == "back":
            dx = placement["length_mm"] - dx
    else:
        dx, dy = hole.u, hole.v
        if panel.hole_view == "front":
            dy = placement["width_mm"] - dy
    return placement["x_mm"] + dx, sheet_width - (placement["y_mm"] + dy)


def _label(placement: Mapping[str, Any], bottom: float) -> list[str]:
    text = f"{placement['part_id']}#{placement['instance']}"
    height = min(_LABEL_HEIGHT, placement["width_mm"] - 2 * _LABEL_MARGIN)
    if height < 5 or len(text) * _LABEL_CHAR_WIDTH * height > placement["length_mm"] - 2 * _LABEL_MARGIN:
        return []  # 板件放不下编号就不标
    return _pairs(
        (0, "TEXT"),
        (8, LAYER_LABEL),
        (10, _num(placement["x_mm"] + _LABEL_MARGIN)),
        (20, _num(bottom + _LABEL_MARGIN)),
        (30, "0.0"),
        (40, _num(height)),
        (1, text),
    )


def render_sheet_dxf(sheet: Mapping[str, Any], panels: Mapping[str, Panel], *, kerf: float, trim: float) -> str:
    """把一张大板的排版结果写成 DXF 文本。"""
    length, width = sheet["length_mm"], sheet["width_mm"]
    entities = _closed_polyline(LAYER_SHEET, [(0, 0), (length, 0), (length, width), (0, width)])
    drill_layers: dict[str, int] = {}
    for placement in sheet["placements"]:
        panel = panels[placement["part_id"]]
        x, y = placement["x_mm"], placement["y_mm"]
        size_x, size_y = placement["length_mm"], placement["width_mm"]
        top, bottom = width - y, width - y - size_y
        entities += _closed_polyline(LAYER_OUTLINE, [(x, bottom), (x + size_x, bottom), (x + size_x, top), (x, top)])
        for hole in panel.holes:
            layer = hole_layer(hole)
            drill_layers.setdefault(layer, _COLOR_BOTTOM if layer.startswith("DRILL_BOTTOM") else _COLOR_TOP)
            center_x, center_y = hole_position(placement, panel, hole, width)
            entities += _pairs(
                (0, "CIRCLE"),
                (8, layer),
                (10, _num(center_x)),
                (20, _num(center_y)),
                (30, "0.0"),
                (40, _num(hole.diameter / 2)),
            )
        entities += _label(placement, bottom)

    layers = [("0", 7), (LAYER_SHEET, _COLOR_SHEET), (LAYER_OUTLINE, _COLOR_OUTLINE), *sorted(drill_layers.items()), (LAYER_LABEL, _COLOR_LABEL)]
    comment = (
        f"product-forge nesting DXF; UNITS=mm; sheet={sheet['sheet_id']}; "
        f"material={sheet['material_id']}; kerf={_num(kerf)}; trim={_num(trim)}"
    )
    lines = _pairs((999, comment))
    lines += _pairs((0, "SECTION"), (2, "HEADER"))
    lines += _pairs((9, "$ACADVER"), (1, "AC1009"))
    lines += _pairs((9, "$INSUNITS"), (70, 4))
    lines += _pairs((9, "$EXTMIN"), (10, "0.0"), (20, "0.0"), (30, "0.0"))
    lines += _pairs((9, "$EXTMAX"), (10, _num(length)), (20, _num(width)), (30, "0.0"))
    lines += _pairs((9, "$LUNITS"), (70, 2), (9, "$LUPREC"), (70, 3))
    lines += _pairs((0, "ENDSEC"))

    lines += _pairs((0, "SECTION"), (2, "TABLES"))
    lines += _pairs((0, "TABLE"), (2, "LTYPE"), (70, 3))
    for name in ("ByBlock", "ByLayer", "Continuous"):
        lines += _pairs((0, "LTYPE"), (2, name), (70, 0), (3, ""), (72, 65), (73, 0), (40, "0.0"))
    lines += _pairs((0, "ENDTAB"))
    lines += _pairs((0, "TABLE"), (2, "LAYER"), (70, len(layers)))
    for name, color in layers:
        lines += _pairs((0, "LAYER"), (2, name), (70, 0), (62, color), (6, "Continuous"))
    lines += _pairs((0, "ENDTAB"))
    lines += _pairs((0, "TABLE"), (2, "STYLE"), (70, 1))
    lines += _pairs(
        (0, "STYLE"), (2, "Standard"), (70, 0), (40, "0.0"), (41, "1.0"), (50, "0.0"), (71, 0), (42, "2.5"), (3, "txt"), (4, "")
    )
    lines += _pairs((0, "ENDTAB"), (0, "ENDSEC"))

    lines += _pairs((0, "SECTION"), (2, "BLOCKS"), (0, "ENDSEC"))
    lines += _pairs((0, "SECTION"), (2, "ENTITIES"))
    lines += entities
    lines += _pairs((0, "ENDSEC"), (0, "EOF"))
    return "\r\n".join(lines) + "\r\n"
