"""几何与工艺引擎：二维排版原语、通用断头锯排版器，以及垂直要实现的接口。"""

from .guillotine import (
    AreaBreakdown,
    NestOptions,
    NestPart,
    NestResult,
    Placement,
    SheetLayout,
    SheetSpec,
    Strip,
    GuillotineNester,
    sheet_area_breakdown,
)
from .interfaces import CostModel, Nester, ProcessEngine
from .primitives import Rect, separation
from .verify import check_inside_sheet, check_no_overlap, check_sheet_area_balance

__all__ = [
    "AreaBreakdown",
    "CostModel",
    "GuillotineNester",
    "NestOptions",
    "NestPart",
    "NestResult",
    "Nester",
    "Placement",
    "ProcessEngine",
    "Rect",
    "SheetLayout",
    "SheetSpec",
    "Strip",
    "check_inside_sheet",
    "check_no_overlap",
    "check_sheet_area_balance",
    "separation",
    "sheet_area_breakdown",
]
