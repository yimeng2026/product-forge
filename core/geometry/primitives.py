"""二维轴对齐矩形原语。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    length: float  # 沿 X 方向的尺寸
    width: float  # 沿 Y 方向的尺寸

    @property
    def x_end(self) -> float:
        return self.x + self.length

    @property
    def y_end(self) -> float:
        return self.y + self.width


def separation(a: Rect, b: Rect) -> float:
    """两个矩形之间的最小间距：沿任一轴分开的距离取较大者；负数表示重叠。"""
    dx = max(a.x - b.x_end, b.x - a.x_end)
    dy = max(a.y - b.y_end, b.y - a.y_end)
    return max(dx, dy)
