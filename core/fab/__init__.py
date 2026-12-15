"""跨行业复用的制造侧工具：DXF 写出、Word 文档、图片、排版汇总。

家具垂直早于本包实现，自带一套渲染代码；这里抽的是两个新垂直共用的部分，
不改动家具垂直的行为。
"""

from .dxf import DxfDocument, circle, line, polyline, text
from .nesting import NestItem, nest, to_dict
from .word import WordDocument

__all__ = [
    "DxfDocument",
    "NestItem",
    "WordDocument",
    "circle",
    "line",
    "nest",
    "polyline",
    "text",
    "to_dict",
]
