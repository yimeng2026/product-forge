"""钣金规格生成器：10 个品类，固定种子可复现。

每个规格生成后都用真实规则包跑一遍评估，只接受无 error 级失败的候选，
因此 `forge generate` 产出的规格必然能通过 `forge batch` 的规则校验。
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import DesignError
from .process import SheetMetalProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 40

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("electrical_cabinet", "电气柜"),
    ("control_box", "控制箱"),
    ("chassis", "机箱"),
    ("bracket", "支架"),
    ("shelf", "层板"),
    ("enclosure", "外壳"),
    ("panel", "面板"),
    ("door", "门板"),
    ("frame", "框架"),
    ("heatsink", "散热件"),
)

SHEET = {"length": 2500.0, "width": 1250.0}
THICKNESS_BY_GRADE = {
    "SPCC": (0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0),
    "SGCC": (0.8, 1.0, 1.2, 1.5, 2.0),
    "SUS304": (0.8, 1.0, 1.5, 2.0, 3.0),
    "AL5052": (1.0, 1.5, 2.0, 3.0),
}
PRICE_BY_GRADE = {"SPCC": 5.6, "SGCC": 7.1, "SUS304": 23.5, "AL5052": 24.0}
RADIUS_FACTOR = {"SPCC": 1.0, "SGCC": 1.0, "SUS304": 1.5, "AL5052": 1.0}
GRADE_CHOICES = {
    "electrical_cabinet": ("SGCC", "SPCC"),
    "control_box": ("SPCC", "SGCC"),
    "chassis": ("SPCC", "AL5052"),
    "bracket": ("SPCC", "SGCC"),
    "shelf": ("SGCC", "SPCC"),
    "enclosure": ("SPCC", "AL5052"),
    "panel": ("AL5052", "SUS304", "SPCC"),
    "door": ("SPCC", "SGCC"),
    "frame": ("SGCC", "SPCC"),
    "heatsink": ("AL5052", "SUS304"),
}

# (名称, 主面宽范围, 主面高范围, 数量范围, 翻边样式, 孔数范围, 是否腰形孔, 是否焊接)
PARTS: dict[str, tuple[tuple[Any, ...], ...]] = {
    "electrical_cabinet": (
        ("侧板", (600, 900), (1200, 1800), (2, 2), "two", (4, 8), False, True),
        ("顶底板", (600, 900), (350, 500), (2, 2), "three", (2, 4), False, False),
        ("背板", (600, 900), (1200, 1800), (1, 1), "none", (2, 4), False, False),
        ("门板", (500, 800), (1000, 1600), (1, 2), "four", (1, 2), False, False),
    ),
    "control_box": (
        ("箱体", (300, 500), (400, 700), (1, 1), "four", (2, 4), False, True),
        ("盖板", (300, 500), (400, 700), (1, 1), "two", (0, 2), False, False),
        ("安装板", (280, 460), (360, 640), (1, 1), "none", (4, 9), False, False),
    ),
    "chassis": (
        ("上盖", (300, 450), (150, 300), (1, 1), "two", (2, 4), False, False),
        ("下壳", (300, 450), (150, 300), (1, 1), "two", (2, 4), False, False),
        ("面板", (300, 450), (60, 120), (1, 1), "none", (2, 6), False, False),
    ),
    "bracket": (
        ("立板", (80, 250), (100, 400), (2, 4), "two", (2, 4), False, False),
        ("底板", (80, 250), (80, 200), (2, 4), "three", (2, 3), False, False),
    ),
    "shelf": (
        ("层板", (300, 900), (200, 600), (1, 3), "two", (2, 6), False, False),
        ("加强筋", (200, 600), (60, 120), (1, 2), "two", (0, 2), False, True),
    ),
    "enclosure": (
        ("主体", (200, 600), (200, 500), (1, 1), "four", (2, 4), False, True),
        ("侧盖", (200, 500), (200, 500), (2, 2), "two", (2, 4), False, False),
    ),
    "panel": (
        ("面板", (200, 800), (150, 450), (1, 2), "none", (4, 12), False, False),
        ("加强条", (150, 800), (30, 60), (1, 2), "two", (0, 0), False, False),
    ),
    "door": (
        ("门板", (300, 800), (400, 1200), (1, 2), "four", (1, 2), False, False),
        ("铰链板", (60, 120), (80, 150), (2, 4), "two", (2, 3), False, False),
    ),
    "frame": (
        ("立柱", (60, 120), (500, 1200), (2, 4), "two", (2, 4), False, True),
        ("横梁", (60, 120), (300, 800), (2, 4), "two", (2, 4), False, True),
    ),
    "heatsink": (
        ("基板", (150, 400), (150, 400), (1, 1), "none", (4, 8), True, False),
        ("支架", (60, 150), (60, 150), (2, 2), "two", (2, 3), False, False),
    ),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "sheetmetal-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    """用真实规则包校验设计；返回（是否无 error 级失败, 首个问题）。"""
    try:
        parts = SheetMetalProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"parts": parts}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(rng: random.Random, key: str) -> dict[str, Any]:
    grade = rng.choice(GRADE_CHOICES[key])
    thickness = rng.choice(THICKNESS_BY_GRADE[grade])
    return {
        "id": f"{grade}-{thickness:g}",
        "name": f"{grade} 钢板" if grade != "AL5052" else "AL5052 铝板",
        "grade": grade,
        "thickness": thickness,
        "sheet": dict(SHEET),
        "price_per_kg": PRICE_BY_GRADE[grade],
        "bend_radius_factor": RADIUS_FACTOR[grade],
    }


def _flange_edges(style: str) -> tuple[str, ...]:
    return {
        "none": (),
        "two": ("left", "right"),
        "three": ("left", "right", "top"),
        "four": ("left", "right", "top", "bottom"),
    }[style]


def _bends(rng: random.Random, style: str, thickness: float, radius: float, width: float, height: float) -> list[dict[str, Any]]:
    edges = _flange_edges(style)
    minimum = math.ceil(radius + 2 * thickness + 6)
    bends = []
    for index, edge in enumerate(edges, start=1):
        limit = width if edge in ("left", "right") else height
        available = max(minimum, min(40, int(limit / 3)))
        flange = rng.randint(minimum, max(minimum, available))
        bends.append({"id": f"B{index}", "edge": edge, "height_mm": float(flange), "angle_deg": 90.0})
    return bends


def _grid_holes(rng: random.Random, width: float, height: float, count: int, thickness: float) -> list[dict[str, Any]]:
    if count <= 0:
        return []
    margin = 60.0
    span_w = max(0.0, width - 2 * margin)
    span_h = max(0.0, height - 2 * margin)
    columns = max(1, min(count, int(round(math.sqrt(max(count * width / max(height, 1.0), 1.0))))))
    rows = max(1, math.ceil(count / columns))
    diameters = [d for d in (6, 8, 10, 12) if d >= max(thickness, 1.0)] or [6]
    holes = []
    index = 0
    for row in range(rows):
        for column in range(columns):
            if index >= count:
                break
            x = margin + (span_w * column / max(1, columns - 1) if columns > 1 else span_w / 2)
            y = margin + (span_h * row / max(1, rows - 1) if rows > 1 else span_h / 2)
            holes.append(
                {
                    "id": f"H{index + 1}",
                    "x_mm": round(x, 1),
                    "y_mm": round(y, 1),
                    "shape": "round",
                    "diameter_mm": float(rng.choice(diameters)),
                }
            )
            index += 1
    return holes


def _slot_holes(rng: random.Random, width: float, height: float) -> list[dict[str, Any]]:
    count = rng.randint(4, 8)
    margin = 55.0
    span_w = max(0.0, width - 2 * margin)
    span_h = max(0.0, height - 2 * margin)
    columns = 2 if span_w >= 60 else 1
    rows = max(1, math.ceil(count / columns))
    slot_width = rng.choice([6.0, 8.0])
    slot_length = rng.choice([24.0, 30.0, 36.0])
    holes = []
    index = 0
    for row in range(rows):
        for column in range(columns):
            if index >= count:
                break
            x = margin + (span_w * column / max(1, columns - 1) if columns > 1 else span_w / 2)
            y = margin + (span_h * row / max(1, rows - 1) if rows > 1 else span_h / 2)
            holes.append(
                {
                    "id": f"S{index + 1}",
                    "x_mm": round(x, 1),
                    "y_mm": round(y, 1),
                    "shape": "slot",
                    "length_mm": slot_length,
                    "width_mm": slot_width,
                }
            )
            index += 1
    return holes


def _finish(rng: random.Random, grade: str) -> str:
    options = ["powder", "powder", "powder"]
    if grade in ("SPCC", "SGCC"):
        options.append("galvanized")
    if grade == "AL5052":
        options.append("anodized")
    options.append("none")
    return rng.choice(options)


def _part(rng: random.Random, recipe: tuple[Any, ...], label: str, material: Mapping[str, Any]) -> dict[str, Any]:
    name, width_range, height_range, quantity_range, style, hole_range, slots, welded = recipe
    width = float(rng.randrange(width_range[0] // 10, width_range[1] // 10 + 1) * 10)
    height = float(rng.randrange(height_range[0] // 10, height_range[1] // 10 + 1) * 10)
    thickness = float(material["thickness"])
    factor = float(material["bend_radius_factor"])
    radius = round(factor * thickness * rng.choice([1.0, 1.25, 1.5]), 2)
    count = rng.randint(*hole_range)
    holes = _slot_holes(rng, width, height) if slots else _grid_holes(rng, width, height, count, thickness)
    weld = round(rng.uniform(60, 220), 1) if welded else 0.0
    return {
        "id": "",
        "name": name,
        "category": label,
        "material": material["id"],
        "quantity": rng.randint(*quantity_range),
        "width_mm": width,
        "height_mm": height,
        "bend_radius_mm": radius,
        "bends": _bends(rng, style, thickness, radius, width, height),
        "holes": holes,
        "weld_length_mm": weld,
        "finish": _finish(rng, str(material["grade"])),
    }


def _design(key: str, label: str, ordinal: int, rng: random.Random, material: dict[str, Any], parts: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "contract": "design.sheetmetal@1.0.0",
        "vertical": "sheetmetal",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "beam_kerf_mm": 0.2,
            "spacing_mm": round(rng.uniform(3.0, 6.0), 1),
            "trim_mm": 10.0,
            "cut_speed_m_per_min": 6.0,
            "bend_minutes_per_line": 0.8,
            "weld_speed_m_per_min": 0.6,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 60.0,
            "powder_per_m2": 45.0,
            "setup_per_part": 6.0,
            "overhead_rate": 0.08,
            "margin_rate": 0.12,
            "tax_rate": 0.13,
        },
        "materials": [material],
        "parts": parts,
    }


def generate_specs(count: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
    if count < 1:
        raise ValueError("数量必须为正整数")
    base, extra = divmod(count, len(CATEGORIES))
    specs: list[tuple[str, dict[str, Any]]] = []
    for position, (key, label) in enumerate(CATEGORIES):
        total = base + (1 if position < extra else 0)
        for ordinal in range(1, total + 1):
            specs.append(_generate_one(key, label, ordinal, seed))
    return specs


def _generate_one(key: str, label: str, ordinal: int, seed: int) -> tuple[str, dict[str, Any]]:
    rng = random.Random(f"product-forge/sheetmetal/{seed}/{key}/{ordinal}")
    last_error = ""
    for attempt in range(_MAX_ATTEMPTS):
        material = _material(rng, key)
        parts = []
        for index, recipe in enumerate(PARTS[key], start=1):
            part = _part(rng, recipe, label, material)
            part["id"] = f"P{index}"
            parts.append(part)
        design = _design(key, label, ordinal, rng, material, parts)
        ok, reason = design_passes(design)
        if ok:
            return (f"sheetmetal-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    parts = design["parts"]
    width = max(float(part["width_mm"]) for part in parts)
    height = max(float(part["height_mm"]) for part in parts)
    return {
        "category": str(parts[0].get("category", "钣金件")),
        "size": f"{width:g}×{height:g}",
    }
