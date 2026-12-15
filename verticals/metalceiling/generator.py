"""金属吊顶/墙面规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import DENSITY, RADIUS_FACTOR, DesignError
from .process import MetalCeilingProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("aluminum_clip_in", "铝扣板"),
    ("aluminum_baffle", "铝方通"),
    ("aluminum_grille", "铝格栅"),
    ("aluminum_clip", "铝挂片"),
    ("honeycomb_panel", "蜂窝铝板"),
    ("aluminum_solid", "铝单板"),
    ("acp", "铝塑板"),
    ("metal_ceiling", "金属吊顶"),
    ("wall_panel", "墙面铝板"),
    ("access_panel", "检修口"),
)

PRICE_BY_KIND = {"aluminum": 320.0, "acp": 180.0, "honeycomb": 680.0}
LABEL_BY_KIND = {"aluminum": "铝板", "acp": "铝塑板", "honeycomb": "蜂窝铝板"}

# w/h：板面宽高；kinds/thick：材料；bends：折边边数；flange：折边高度范围；coating：可选涂层
# perforation：是否冲孔；screw：检修口四角螺钉孔；keel：龙骨间距范围；qty：数量
SPECS: dict[str, dict[str, Any]] = {
    "aluminum_clip_in": dict(w=(300, 600), h=(300, 600), kinds=("aluminum",), thick=(1.0, 1.5), bends=4, flange=(20, 25), coating=("powder",), keel=(600, 1200), qty=(4, 20)),
    "aluminum_baffle": dict(w=(100, 200), h=(1000, 2000), kinds=("aluminum",), thick=(1.0, 1.5, 2.0), bends=2, flange=(15, 30), coating=("pvdf", "powder"), keel=(600, 1200), qty=(2, 10)),
    "aluminum_grille": dict(w=(300, 600), h=(300, 600), kinds=("aluminum",), thick=(1.0, 1.5), bends=4, flange=(15, 25), coating=("powder",), perforation=True, keel=(600, 1200), qty=(2, 10)),
    "aluminum_clip": dict(w=(100, 200), h=(1000, 2000), kinds=("aluminum",), thick=(1.0, 1.5, 2.0), bends=2, flange=(15, 25), coating=("powder",), keel=(600, 1200), qty=(2, 10)),
    "honeycomb_panel": dict(w=(600, 1100), h=(600, 2000), kinds=("honeycomb",), thick=(10.0, 15.0, 20.0), bends=4, flange=(30, 45), coating=("pvdf", "powder"), keel=(600, 900), qty=(1, 4)),
    "aluminum_solid": dict(w=(600, 1100), h=(600, 2000), kinds=("aluminum",), thick=(2.0, 2.5, 3.0), bends=4, flange=(25, 40), coating=("pvdf",), keel=(500, 900), qty=(1, 4)),
    "acp": dict(w=(600, 1100), h=(600, 2000), kinds=("acp",), thick=(3.0, 4.0), bends=4, flange=(15, 30), coating=("pvdf", "powder"), keel=(500, 900), qty=(1, 6)),
    "metal_ceiling": dict(w=(600, 1100), h=(600, 1200), kinds=("aluminum",), thick=(1.0, 1.5, 2.0), bends=4, flange=(20, 30), coating=("powder",), keel=(600, 1200), qty=(4, 16)),
    "wall_panel": dict(w=(600, 1100), h=(1000, 2000), kinds=("aluminum",), thick=(1.5, 2.0, 2.5, 3.0), bends=4, flange=(20, 40), coating=("pvdf", "powder"), keel=(400, 600), qty=(1, 4)),
    "access_panel": dict(w=(300, 600), h=(300, 600), kinds=("aluminum",), thick=(1.5, 2.0), bends=4, flange=(20, 30), coating=("powder",), screw=True, keel=(600, 800), qty=(1, 6)),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "metalceiling-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = MetalCeilingProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(rng: random.Random, spec: Mapping[str, Any]) -> dict[str, Any]:
    kind = rng.choice(spec["kinds"])
    thickness = rng.choice(spec["thick"])
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{LABEL_BY_KIND[kind]} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": PRICE_BY_KIND[kind],
        "density_kg_m3": DENSITY[kind],
    }


def _edges(count: int) -> list[str]:
    order = ["left", "right", "top", "bottom"]
    return order[:count]


def _flange(rng: random.Random, spec: Mapping[str, Any], kind: str, thickness: float, width: float, height: float) -> float:
    radius = RADIUS_FACTOR[kind] * thickness
    required = max(30.0, radius + thickness + 2.0) if kind == "honeycomb" else max(10.0, radius + thickness + 2.0)
    low = max(required, float(spec["flange"][0]))
    high = min(float(spec["flange"][1]), 0.3 * min(width, height))
    if high < low:
        high = low
    steps = max(1, int((high - low) // 5.0))
    return float(low + 5 * rng.randint(0, steps))


def _perforation(rng: random.Random, width: float, height: float, thickness: float) -> dict[str, Any]:
    diameter = float(rng.choice([15.0, 18.0, 20.0, 22.0, 25.0]))
    margin = max(2.0 * thickness, 3.0) + diameter / 2.0 + 5.0
    max_cols = int((width - 2 * margin) // (diameter + 6.0)) + 1
    max_rows = int((height - 2 * margin) // (diameter + 6.0)) + 1
    cols = rng.randint(min(2, max_cols), min(max_cols, 6)) if max_cols >= 2 else 1
    rows = rng.randint(min(2, max_rows), min(max_rows, 6)) if max_rows >= 2 else 1
    return {"rows": rows, "cols": cols, "diameter_mm": diameter, "margin_mm": round(margin, 1)}


def _screws(width: float, height: float) -> list[dict[str, Any]]:
    margin = 40.0
    points = [(margin, margin), (width - margin, margin), (margin, height - margin), (width - margin, height - margin)]
    return [{"id": f"H{index + 1}", "x_mm": round(x, 1), "y_mm": round(y, 1), "diameter_mm": 8.0, "kind": "screw"} for index, (x, y) in enumerate(points)]


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], material: Mapping[str, Any]) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    thickness = float(material["thickness"])
    flange = _flange(rng, spec, str(material["kind"]), thickness, width, height)
    edges = _edges(int(spec["bends"]))
    bends = [{"id": f"B{index + 1}", "edge": edge, "height_mm": flange, "angle_deg": 90.0} for index, edge in enumerate(edges)]

    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "height_mm": height,
        "coating": rng.choice(spec["coating"]),
        "keel_spacing_mm": float(rng.randrange(spec["keel"][0], spec["keel"][1] + 1, 50)),
        "bends": bends,
    }
    if spec.get("perforation"):
        raw["perforation"] = _perforation(rng, width, height, thickness)
    if spec.get("screw"):
        raw["holes"] = _screws(width, height)
    return raw


def _design(rng: random.Random, label: str, ordinal: int, material: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract": "design.metalceiling@1.0.0",
        "vertical": "metalceiling",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "laser_kerf_mm": 0.2,
            "spacing_mm": round(rng.uniform(3.0, 10.0), 1),
            "trim_mm": 10.0,
            "panel_gap_mm": round(rng.uniform(4.0, 10.0), 1),
            "cut_speed_m_per_min": 15.0,
            "bend_m_per_min": 8.0,
            "punch_holes_per_min": 60.0,
            "weld_m_per_min": 1.5,
            "coat_m2_per_hour": 18.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 85.0,
            "coating_per_m2": 70.0,
            "keel_per_m": 18.0,
            "hanger_price": 2.5,
            "setup_per_item": 10.0,
            "overhead_rate": 0.09,
            "margin_rate": 0.15,
            "tax_rate": 0.13,
        },
        "materials": [material],
        "items": [item],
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
    rng = random.Random(f"product-forge/metalceiling/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        material = _material(rng, spec)
        item = _item(rng, key, label, spec, material)
        design = _design(rng, label, ordinal, material, item)
        ok, reason = design_passes(design)
        if ok:
            return (f"metalceiling-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    label = {
        "aluminum_clip_in": "铝扣板",
        "aluminum_baffle": "铝方通",
        "aluminum_grille": "铝格栅",
        "aluminum_clip": "铝挂片",
        "honeycomb_panel": "蜂窝铝板",
        "aluminum_solid": "铝单板",
        "acp": "铝塑板",
        "metal_ceiling": "金属吊顶",
        "wall_panel": "墙面铝板",
        "access_panel": "检修口",
    }.get(str(items[0].get("category", "")), "金属板")
    return {"category": label, "size": f"{width:g}×{height:g}"}
