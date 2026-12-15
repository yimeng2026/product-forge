"""AutoCAD R12（AC1009）ASCII DXF 的最小写出器。

只用 POLYLINE、LINE、CIRCLE、TEXT 四种图元，坐标单位为毫米，行尾 CRLF，内容纯 ASCII。
R12 没有标准单位字段，文件头用 999 注释与 $INSUNITS=4 声明毫米。
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

MAX_LAYER_NAME = 31
_R12_VER = "AC1009"


def _num(value: float, digits: int = 4) -> str:
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def layer_num(value: float) -> str:
    """图层名里的数字：保留 3 位小数并把小数点换成下划线。"""
    return _num(value, 3).replace(".", "_").replace("-", "_")


def _pairs(*items: tuple[int, Any]) -> list[str]:
    lines: list[str] = []
    for code, value in items:
        lines.append(f"{code:>3}")
        lines.append(str(value))
    return lines


def polyline(layer: str, points: Iterable[tuple[float, float]], *, closed: bool = True) -> list[str]:
    lines = _pairs((0, "POLYLINE"), (8, layer), (66, 1), (10, "0.0"), (20, "0.0"), (30, "0.0"), (70, 1 if closed else 0))
    for x, y in points:
        lines += _pairs((0, "VERTEX"), (8, layer), (10, _num(x)), (20, _num(y)), (30, "0.0"), (70, 0))
    lines += _pairs((0, "SEQEND"), (8, layer))
    return lines


def line(layer: str, start: tuple[float, float], end: tuple[float, float]) -> list[str]:
    return _pairs(
        (0, "LINE"), (8, layer),
        (10, _num(start[0])), (20, _num(start[1])), (30, "0.0"),
        (11, _num(end[0])), (21, _num(end[1])), (31, "0.0"),
    )


def circle(layer: str, center: tuple[float, float], radius: float) -> list[str]:
    return _pairs(
        (0, "CIRCLE"), (8, layer),
        (10, _num(center[0])), (20, _num(center[1])), (30, "0.0"), (40, _num(radius)),
    )


def text(layer: str, at: tuple[float, float], value: str, height: float = 20.0) -> list[str]:
    return _pairs(
        (0, "TEXT"), (8, layer),
        (10, _num(at[0])), (20, _num(at[1])), (30, "0.0"), (40, _num(height)), (1, value),
    )


def check_layer_name(name: str) -> str:
    if len(name) > MAX_LAYER_NAME:
        raise ValueError(f"图层名 {name!r} 超过 R12 的 {MAX_LAYER_NAME} 字符上限")
    return name


class DxfDocument:
    """按图层收集图元，最后渲染为 R12 DXF 文本。"""

    def __init__(self, *, comment: str, extent: tuple[float, float]) -> None:
        self._comment = comment
        self._extent = extent
        self._layers: dict[str, int] = {"0": 7}
        self._entities: list[str] = []

    def add_layer(self, name: str, color: int) -> None:
        self._layers.setdefault(check_layer_name(name), color)

    def add(self, entities: Sequence[str], *layers: str) -> None:
        for layer in layers:
            self._layers.setdefault(check_layer_name(layer), 7)
        self._entities.extend(entities)

    def render(self) -> str:
        length, width = self._extent
        lines = _pairs((999, self._comment))
        lines += _pairs((0, "SECTION"), (2, "HEADER"))
        lines += _pairs((9, "$ACADVER"), (1, _R12_VER))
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
        lines += _pairs((0, "TABLE"), (2, "LAYER"), (70, len(self._layers)))
        for name, color in self._layers.items():
            lines += _pairs((0, "LAYER"), (2, name), (70, 0), (62, color), (6, "Continuous"))
        lines += _pairs((0, "ENDTAB"))
        lines += _pairs((0, "TABLE"), (2, "STYLE"), (70, 1))
        lines += _pairs(
            (0, "STYLE"), (2, "Standard"), (70, 0), (40, "0.0"), (41, "1.0"), (50, "0.0"), (71, 0), (42, "2.5"), (3, "txt"), (4, "")
        )
        lines += _pairs((0, "ENDTAB"), (0, "ENDSEC"))

        lines += _pairs((0, "SECTION"), (2, "BLOCKS"), (0, "ENDSEC"))
        lines += _pairs((0, "SECTION"), (2, "ENTITIES"))
        lines += self._entities
        lines += _pairs((0, "ENDSEC"), (0, "EOF"))
        return "\r\n".join(lines) + "\r\n"
