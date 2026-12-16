"""行业垂直：每个子包提供 ``get_vertical()``。"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.pipeline import Vertical

VERTICALS = (
    "furniture",
    "sheetmetal",
    "stone",
    "signage",
    "packaging",
    "wooddoor",
    "metalceiling",
    "switchgear",
    "labfurniture",
    "flooring",
    "exhibition",
    "officefurniture",
    "hospitalityfurniture",
    "aluminum",
    "collectible",
    "solarmount",
    "medicalfurniture",
    "seniorfurniture",
)


def load_vertical(name: str) -> "Vertical":
    if name not in VERTICALS:
        raise LookupError(f"未知垂直 {name!r}，可用：{', '.join(VERTICALS)}")
    module = importlib.import_module(f"verticals.{name}")
    return module.get_vertical()
