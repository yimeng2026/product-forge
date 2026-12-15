"""包装/纸箱规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import ECT_KN_PER_M, DesignError
from .process import PackagingProcessEngine, blank_of
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("carton", "纸箱"),
    ("color_box", "彩盒"),
    ("bag", "手提袋"),
    ("display_box", "展示盒"),
    ("label", "标签"),
    ("insert", "内衬"),
    ("tray", "托盘"),
    ("floor_stand", "纸展架"),
    ("envelope", "信封"),
    ("card_box", "卡盒"),
)

# 纸板库：类型 + 楞型 → 厚度 mm、克重 g/m²、纸板长宽、每张价格
BOARD: dict[tuple[str, str | None], tuple[float, float, float, float, float]] = {
    ("corrugated", "B"): (3.0, 450.0, 2400.0, 1200.0, 18.0),
    ("corrugated", "C"): (4.0, 550.0, 2400.0, 1200.0, 22.0),
    ("corrugated", "E"): (1.5, 350.0, 2400.0, 1200.0, 12.0),
    ("kraft", None): (0.15, 120.0, 1000.0, 700.0, 1.6),
    ("white_card", None): (0.35, 300.0, 1000.0, 700.0, 3.2),
    ("coated", None): (0.30, 250.0, 1000.0, 700.0, 2.8),
}

# w/d/h：成品尺寸范围；kinds/flutes：可用纸种与楞型；flap：摇盖或封口边；
# glue：粘口宽度；print：印刷色数；qty：数量；load：堆码载荷
SPECS: dict[str, dict[str, Any]] = {
    "carton": dict(kinds=("corrugated",), flutes=("B", "C", "E"), w=(200, 600), d=(150, 400), h=(150, 500), flap=(30, 60), glue=(15, 25), print=(1, 2), qty=(10, 60), load=(8, 25)),
    "color_box": dict(kinds=("white_card", "coated"), flutes=(None,), w=(100, 240), d=(60, 150), h=(50, 150), flap=(12, 25), glue=(12, 20), print=(1, 4), qty=(20, 80), load=(0, 0)),
    "bag": dict(kinds=("kraft",), flutes=(None,), w=(160, 250), d=(60, 120), h=(250, 420), flap=(30, 50), glue=(15, 25), print=(1, 2), qty=(10, 40), load=(0, 0)),
    "display_box": dict(kinds=("corrugated",), flutes=("E", "B"), w=(200, 450), d=(80, 200), h=(150, 350), flap=(0, 0), glue=(0, 0), print=(1, 2), qty=(10, 40), load=(3, 12)),
    "label": dict(kinds=("coated", "white_card"), flutes=(None,), w=(40, 160), d=(0, 0), h=(20, 90), flap=(0, 0), glue=(0, 0), print=(1, 4), qty=(100, 200), load=(0, 0)),
    "insert": dict(kinds=("corrugated", "white_card"), flutes=(None, "E"), w=(200, 500), d=(0, 0), h=(150, 350), flap=(0, 0), glue=(0, 0), print=(0, 1), qty=(20, 60), load=(0, 0)),
    "tray": dict(kinds=("corrugated",), flutes=("B", "E"), w=(250, 600), d=(60, 150), h=(40, 120), flap=(0, 0), glue=(0, 0), print=(0, 2), qty=(20, 60), load=(3, 10)),
    "floor_stand": dict(kinds=("corrugated",), flutes=("B", "C"), w=(450, 700), d=(0, 0), h=(700, 1000), flap=(60, 90), glue=(0, 0), print=(2, 4), qty=(5, 20), load=(0, 0)),
    "envelope": dict(kinds=("kraft",), flutes=(None,), w=(160, 260), d=(0, 0), h=(90, 160), flap=(20, 30), glue=(12, 18), print=(0, 2), qty=(50, 150), load=(0, 0)),
    "card_box": dict(kinds=("white_card",), flutes=(None,), w=(60, 160), d=(40, 100), h=(20, 80), flap=(10, 20), glue=(12, 18), print=(1, 3), qty=(50, 150), load=(0, 0)),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "packaging-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = PackagingProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(rng: random.Random, spec: Mapping[str, Any]) -> dict[str, Any]:
    kind = rng.choice(spec["kinds"])
    flute = rng.choice([value for value in spec["flutes"] if value]) if kind == "corrugated" else None
    thickness, grammage, length, width, price = BOARD[(kind, flute)]
    return {
        "id": f"{kind}-{flute or 'none'}",
        "name": f"{kind}-{flute or 'none'}-{grammage:g}",
        "kind": kind,
        "flute": flute,
        "grammage": grammage,
        "thickness": thickness,
        "sheet": {"length": length, "width": width},
        "price_per_sheet": price,
    }


def _step(rng: random.Random, low: int, high: int) -> float:
    return float(rng.randrange(low // 10, high // 10 + 1) * 10)


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], material: Mapping[str, Any]) -> dict[str, Any]:
    width = _step(rng, spec["w"][0], spec["w"][1])
    depth = _step(rng, spec["d"][0], spec["d"][1]) if spec["d"][1] > 0 else 0.0
    height = _step(rng, spec["h"][0], spec["h"][1])
    flap = float(rng.uniform(*spec["flap"])) if spec["flap"][1] > 0 else 0.0
    glue = float(rng.uniform(*spec["glue"])) if spec["glue"][1] > 0 else 0.0
    flap = round(flap, 0)
    glue = round(glue, 0)

    blank_width, blank_height, creases = blank_of(key, width, depth, height, glue_tab=glue, flap=flap)
    thickness = float(material["thickness"])
    crease_width = round(rng.uniform(1.6, 2.6) * thickness, 2)

    print_colors = rng.randint(*spec["print"])
    print_area = 0.0
    bleed = 0.0
    if print_colors > 0:
        ratio = rng.uniform(0.85, 0.95) if key == "label" else rng.uniform(0.35, 0.8)
        print_area = round(blank_width * blank_height * ratio / 1_000_000, 6)
        bleed = round(rng.uniform(2.5, 6.0), 1)

    load = 0.0
    if material["flute"] and spec["load"][1] > 0:
        perimeter = 2 * (width + depth) / 1000.0
        capacity = ECT_KN_PER_M[material["flute"]] * perimeter * 0.04 * 1000.0 / 9.80665
        low = min(spec["load"][0], int(capacity * 0.7))
        high = max(low, min(spec["load"][1], int(capacity * 0.8)))
        load = float(rng.randint(low, high))

    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "depth_mm": depth,
        "height_mm": height,
        "glue_tab_mm": glue,
        "flap_mm": flap,
        "bleed_mm": bleed,
        "crease_width_mm": crease_width,
        "print_colors": print_colors,
        "print_area_m2": print_area,
        "load_kg": load,
    }
    return raw


def _design(rng: random.Random, label: str, ordinal: int, material: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "contract": "design.packaging@1.0.0",
        "vertical": "packaging",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "die_kerf_mm": 0.7,
            "spacing_mm": round(rng.uniform(5.0, 12.0), 1),
            "trim_mm": 15.0,
            "die_speed_m_per_min": 12.0,
            "crease_speed_m_per_min": 30.0,
            "print_speed_m2_per_min": 8.0,
            "glue_minutes_per_box": 0.6,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 75.0,
            "print_per_m2_per_color": 12.0,
            "setup_per_item": 60.0,
            "overhead_rate": 0.08,
            "margin_rate": 0.15,
            "tax_rate": 0.13,
        },
        "materials": [material],
        "items": items,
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
    rng = random.Random(f"product-forge/packaging/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        material = _material(rng, spec)
        item = _item(rng, key, label, spec, material)
        design = _design(rng, label, ordinal, material, [item])
        ok, reason = design_passes(design)
        if ok:
            return (f"packaging-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    depth = max(float(item["depth_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    size = f"{width:g}×{depth:g}×{height:g}" if depth > 0 else f"{width:g}×{height:g}"
    return {"category": _category_label(items[0]["category"]), "size": size}


def _category_label(key: str) -> str:
    return dict(CATEGORIES)[key]
