"""石材/玻璃规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import DesignError, rect_gap
from .process import StoneProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 60
SHEET = {"length": 3200.0, "width": 1600.0}
PRICE_BY_KIND = {"granite": 480.0, "marble": 620.0, "quartz": 760.0, "glass": 420.0}
PROFILE_MIN_THICKNESS = {"flat": 15.0, "polished": 15.0, "bevel": 15.0, "bullnose": 20.0, "ogee": 30.0}
EDGES = ("L1", "L2", "W1", "W2")

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("countertop", "台面"),
    ("bathroom_top", "浴室台"),
    ("desk_top", "桌面"),
    ("wall_panel", "墙面"),
    ("stair_tread", "楼梯踏步"),
    ("windowsill", "窗台"),
    ("bar_counter", "吧台"),
    ("floor_tile", "地砖"),
    ("column_cladding", "柱面"),
    ("sign_panel", "标识板"),
)

SPECS: dict[str, dict[str, Any]] = {
    "countertop": dict(w=(1400, 3000), h=(500, 700), kinds=("quartz", "granite"), cutouts=("sink", "hob"), holes=(1, 3), qty=(1, 1), secondary=("挡水条", (1400, 3000), (60, 100))),
    "bathroom_top": dict(w=(600, 1400), h=(450, 600), kinds=("marble", "quartz"), cutouts=("sink",), holes=(2, 2), qty=(1, 1), secondary=("挡水条", (600, 1400), (60, 90))),
    "desk_top": dict(w=(1000, 2000), h=(600, 900), kinds=("glass", "quartz"), cutouts=("socket",), holes=(0, 2), qty=(1, 1), secondary=("走线盖", (200, 400), (120, 200))),
    "wall_panel": dict(w=(600, 1600), h=(400, 1200), kinds=("marble", "granite"), cutouts=(), holes=(0, 2), qty=(1, 2), secondary=None),
    "stair_tread": dict(w=(900, 1400), h=(280, 350), kinds=("granite",), cutouts=(), holes=(0, 0), qty=(2, 4), secondary=("立板", (900, 1400), (150, 180))),
    "windowsill": dict(w=(800, 2000), h=(200, 350), kinds=("granite", "marble"), cutouts=(), holes=(0, 0), qty=(1, 2), secondary=None),
    "bar_counter": dict(w=(1200, 2400), h=(500, 700), kinds=("quartz", "granite"), cutouts=("socket",), holes=(1, 2), qty=(1, 1), secondary=("前挡", (1200, 2400), (80, 120))),
    "floor_tile": dict(w=(300, 800), h=(300, 800), kinds=("granite", "quartz"), cutouts=(), holes=(0, 0), qty=(2, 6), secondary=None),
    "column_cladding": dict(w=(300, 600), h=(800, 2000), kinds=("marble",), cutouts=("socket",), holes=(0, 0), qty=(2, 4), secondary=None),
    "sign_panel": dict(w=(300, 1200), h=(200, 600), kinds=("glass", "marble"), cutouts=(), holes=(2, 4), qty=(1, 2), secondary=None),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "stone-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        pieces = StoneProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"pieces": pieces}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(rng: random.Random, spec: Mapping[str, Any]) -> dict[str, Any]:
    kind = rng.choice(spec["kinds"])
    thickness = rng.choice((15.0, 20.0) if kind == "glass" else (15.0, 20.0, 30.0))
    label = {"granite": "花岗岩", "marble": "大理石", "quartz": "石英石", "glass": "玻璃"}[kind]
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{label} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": dict(SHEET),
        "price_per_m2": PRICE_BY_KIND[kind],
    }


def _profile(rng: random.Random, spec: Mapping[str, Any], kind: str, thickness: float) -> str:
    if kind == "glass":
        options = ["polished", "bevel", "flat"]
    else:
        options = ["polished", "bullnose", "bevel", "ogee"]
    options = [option for option in options if PROFILE_MIN_THICKNESS[option] <= thickness]
    return rng.choice(options)


def _margin(kind: str) -> float:
    return 60.0 if kind == "glass" else 80.0


def _gaps(kind: str) -> tuple[float, float]:
    return (70.0, 15.0) if kind == "glass" else (100.0, 25.0)


def _fits(rect: tuple[float, float, float, float], occupied: Sequence[tuple[str, tuple[float, float, float, float]]], new_kind: str, material_kind: str) -> bool:
    cutout_gap, hole_gap = _gaps(material_kind)
    for existing_kind, other in occupied:
        limit = cutout_gap if (new_kind == "cutout" and existing_kind == "cutout") else hole_gap
        if rect_gap(rect, other) < limit:
            return False
    return True


def _try_place(
    rng: random.Random,
    width: float,
    height: float,
    size: tuple[float, float],
    occupied: Sequence[tuple[str, tuple[float, float, float, float]]],
    kind: str,
    material_kind: str,
    *,
    tries: int = 80,
) -> tuple[float, float, float, float] | None:
    margin = _margin(material_kind)
    span_w = width - 2 * margin - size[0]
    span_h = height - 2 * margin - size[1]
    if span_w < 0 or span_h < 0:
        return None
    for _ in range(tries):
        x = margin + span_w * rng.random()
        y = margin + span_h * rng.random()
        rect = (round(x, 1), round(y, 1), round(x + size[0], 1), round(y + size[1], 1))
        if _fits(rect, occupied, kind, material_kind):
            return rect
    return None


def _cutouts(rng: random.Random, spec: Mapping[str, Any], width: float, height: float, kind: str) -> list[dict[str, Any]]:
    options = spec.get("cutouts") or ()
    if not options:
        return []
    target_count = rng.randint(1, 2) if len(options) > 1 else 1
    occupied: list[tuple[str, tuple[float, float, float, float]]] = []
    result: list[dict[str, Any]] = []
    for index in range(target_count):
        cutout_kind = rng.choice(options)
        if cutout_kind == "sink":
            target = (rng.uniform(500, 720), rng.uniform(380, 430))
        elif cutout_kind == "hob":
            target = (rng.uniform(520, 680), rng.uniform(360, 400))
        else:
            target = (rng.uniform(90, 140), rng.uniform(90, 140))
        margin = _margin(kind)
        size = (min(target[0], width - 2 * margin), min(target[1], height - 2 * margin))
        if size[0] < 80 or size[1] < 80:
            continue
        rect = _try_place(rng, width, height, size, occupied, "cutout", kind)
        if rect is None:
            continue
        occupied.append(("cutout", rect))
        result.append(
            {
                "id": f"K{index + 1}",
                "kind": cutout_kind,
                "x_mm": rect[0],
                "y_mm": rect[1],
                "width_mm": round(rect[2] - rect[0], 1),
                "height_mm": round(rect[3] - rect[1], 1),
            }
        )
    return result


def _holes(rng: random.Random, spec: Mapping[str, Any], width: float, height: float, kind: str, index_start: int = 1) -> list[dict[str, Any]]:
    low, high = spec.get("holes", (0, 0))
    count = rng.randint(low, high)
    diameter = 25.0 if kind == "glass" else 35.0
    occupied: list[tuple[str, tuple[float, float, float, float]]] = []
    holes = []
    for index in range(count):
        rect = _try_place(rng, width, height, (diameter, diameter), occupied, "hole", kind, tries=60)
        if rect is None:
            continue
        occupied.append(("hole", rect))
        holes.append(
            {
                "id": f"H{index_start + index}",
                "x_mm": round((rect[0] + rect[2]) / 2, 1),
                "y_mm": round((rect[1] + rect[3]) / 2, 1),
                "diameter_mm": diameter,
            }
        )
    return holes


def _chamfers(rng: random.Random, profiled: Sequence[str], thickness: float) -> list[dict[str, Any]]:
    ceiling = thickness * 0.25
    options = [size for size in (2.0, 3.0, 4.0, 5.0) if size <= ceiling]
    if not options or rng.random() < 0.4:
        return []
    edge = rng.choice([edge for edge in EDGES if edge not in profiled])
    return [{"id": "C1", "edge": edge, "size_mm": rng.choice(options)}]


def _main_piece(
    rng: random.Random,
    key: str,
    label: str,
    spec: Mapping[str, Any],
    material: Mapping[str, Any],
) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    profile = _profile(rng, spec, str(material["kind"]), float(material["thickness"]))
    profiled = () if profile == "flat" else tuple(rng.sample(EDGES, rng.randint(1, 3)))
    return {
        "id": "P1",
        "name": label,
        "category": label,
        "material": material["id"],
        "quantity": rng.randint(*spec.get("qty", (1, 1))),
        "width_mm": width,
        "height_mm": height,
        "edge_profile": profile,
        "profiled_edges": list(profiled),
        "chamfers": _chamfers(rng, profiled, float(material["thickness"])),
        "cutouts": _cutouts(rng, spec, width, height, str(material["kind"])),
        "holes": _holes(rng, spec, width, height, str(material["kind"])),
    }


def _secondary_piece(rng: random.Random, spec: Mapping[str, Any], material: Mapping[str, Any]) -> dict[str, Any] | None:
    secondary = spec.get("secondary")
    if not secondary:
        return None
    name, width_range, height_range = secondary
    width = float(rng.randrange(width_range[0] // 10, width_range[1] // 10 + 1) * 10)
    height = float(rng.randrange(height_range[0] // 10, height_range[1] // 10 + 1) * 10)
    return {
        "id": "P2",
        "name": name,
        "category": spec.get("label", ""),
        "material": material["id"],
        "quantity": 1,
        "width_mm": width,
        "height_mm": height,
        "edge_profile": "polished",
        "profiled_edges": ["L2"],
        "chamfers": [],
        "cutouts": [],
        "holes": [],
    }


def _design(label: str, ordinal: int, rng: random.Random, material: dict[str, Any], pieces: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "contract": "design.stone@1.0.0",
        "vertical": "stone",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "blade_kerf_mm": 5.0,
            "spacing_mm": round(rng.uniform(8.0, 14.0), 1),
            "trim_mm": 15.0,
            "cut_speed_m_per_min": 2.5,
            "polish_minutes_per_m": 3.0,
            "chamfer_minutes_per_m": 1.2,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 90.0,
            "edge_price_per_m": {"flat": 25.0, "polished": 60.0, "bevel": 90.0, "bullnose": 120.0, "ogee": 150.0},
            "cutout_price": {"sink": 80.0, "hob": 60.0, "socket": 25.0},
            "hole_price": 15.0,
            "chamfer_per_m": 40.0,
            "setup_per_piece": 20.0,
            "overhead_rate": 0.09,
            "margin_rate": 0.14,
            "tax_rate": 0.13,
        },
        "materials": [material],
        "pieces": pieces,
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
    rng = random.Random(f"product-forge/stone/{seed}/{key}/{ordinal}")
    spec = dict(SPECS[key])
    spec["label"] = label
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        material = _material(rng, spec)
        pieces = [_main_piece(rng, key, label, spec, material)]
        secondary = _secondary_piece(rng, spec, material)
        if secondary is not None:
            pieces.append(secondary)
        design = _design(label, ordinal, rng, material, pieces)
        ok, reason = design_passes(design)
        if ok:
            return (f"stone-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    pieces = design["pieces"]
    width = max(float(piece["width_mm"]) for piece in pieces)
    height = max(float(piece["height_mm"]) for piece in pieces)
    return {"category": str(pieces[0].get("category", "石材件")), "size": f"{width:g}×{height:g}"}
