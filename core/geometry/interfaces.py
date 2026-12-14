"""工艺/几何引擎接口。

平台只定义接口，具体实现由各垂直提供（或直接使用平台自带的通用排版器）。
接口是结构化的 Protocol：实现类无需继承，只要方法签名一致即可。
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from .guillotine import NestOptions, NestPart, NestResult, SheetSpec


@runtime_checkable
class ProcessEngine(Protocol):
    """工艺引擎：把设计分解为可制造件，并附上加工特征（开孔、封边等）。"""

    def process(self, design: Mapping[str, Any], params: Mapping[str, Any]) -> Sequence[Any]:
        """返回可制造件列表；每个元素由垂直自行定义，但必须能序列化为契约要求的结构。"""


@runtime_checkable
class Nester(Protocol):
    """排版引擎：把可制造件排到板材上，互不重叠并留出锯缝与余量。"""

    def nest(self, parts: Sequence[NestPart], sheets: Sequence[SheetSpec], options: NestOptions) -> NestResult:
        """返回排版结果；排不下的件记在 ``unplaced`` 中。"""


@runtime_checkable
class CostModel(Protocol):
    """成本模型：由设计、可制造件与排版结果计算用料与报价。"""

    def cost(self, design: Mapping[str, Any], panels: Sequence[Any], nesting: NestResult) -> Any:
        """返回报价对象；必须能序列化为契约要求的结构。"""
