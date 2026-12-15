"""地板/木饰面规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import (
    CATEGORY_SPEC,
    DENSITY,
    MOISTURE_BAND,
    WEAR_LAYER,
    DesignError,
    joint_dimensions,
)
from .process import FlooringProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("solid_wood_floor", "实木地板"),
    ("engineered_floor", "多层实木地板"),
    ("laminate_floor", "强化地板"),
    ("spc_floor", "SPC 石塑地板"),
    ("herringbone", "人字拼"),
    ("chevron", "鱼骨拼"),
    ("wall_panel", "护墙板"),
    ("skirting", "踢脚线"),
    ("stair_tread", "楼梯踏步"),
    ("edge_trim", "收边条"),
)

# 单片尺寸（mm）、铺装面积（m²）与板材规格。
SPECS: dict[str, dict[str, Any]] = {
    "solid_wood_floor": dict(length=(900, 1800), width=(120, 180), coverage=(3.0, 7.0), sheet=(2440.0, 1220.0)),
    "engineered_floor": dict(length=(1200, 2200), width=(150, 220), coverage=(3.0, 7.0), sheet=(2440.0, 1220.0)),
    "laminate_floor": dict(length=(1200, 1800), width=(150, 200), coverage=(3.0, 7.0), sheet=(2440.0, 1220.0)),
    "spc_floor": dict(length=(1200, 1800), width=(150, 200), coverage=(3.0, 7.0), sheet=(2440.0, 1220.0)),
    "herringbone": dict(width=(100, 160), ratio=(4.0, 7.0), coverage=(3.0, 6.0), sheet=(2440.0, 1220.0)),
    "chevron": dict(width=(100, 160), ratio=(4.0, 7.0), coverage=(3.0, 6.0), sheet=(2440.0, 1220.0)),
    "wall_panel": dict(length=(1800, 2380), width=(400, 800), coverage=(3.0, 6.0), sheet=(2440.0, 1220.0)),
    "skirting": dict(length=(2200, 2380), width=(60, 150), coverage=(2.0, 5.0), sheet=(2440.0, 1220.0)),
    "stair_tread": dict(length=(900, 1400), width=(240, 320), coverage=(1.5, 4.0), sheet=(2440.0, 1220.0)),
    "edge_trim": dict(length=(900, 1150), width=(30, 60), coverage=(0.6, 2.0), sheet=(1200.0, 600.0)),
}

PRICE_BY_KIND = {"oak": 168.0, "walnut": 216.0, "plywood": 96.0, "spc": 78.0, "mdf": 62.0}
LABEL_BY_KIND = {"oak": "橡木", "walnut": "胡桃木", "plywood": "多层板", "spc": "石塑基材", "mdf": "密度板"}
SURFACE_LABEL = {"uv": "UV 涂装", "melamine": "三聚氰胺", "wear_layer": "耐磨层"}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "flooring-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = FlooringProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(kind: str, thickness: float, surface: str, wear_class: str, sheet: tuple[float, float], moisture: float) -> dict[str, Any]:
    base = PRICE_BY_KIND[kind]
    premium = {"uv": 1.0, "melamine": 0.9, "wear_layer": 1.1}[surface]
    price = round(base * (0.75 + 0.5 * thickness / 12.0) * premium, 1)
    wear_layer = float(WEAR_LAYER.get(kind, WEAR_LAYER["default"]).get(wear_class, 0.0)) if surface == "wear_layer" else 0.0
    return {
        "id": f"{kind}-{thickness:g}-{surface}",
        "name": f"{LABEL_BY_KIND[kind]} {thickness:g} mm（{SURFACE_LABEL[surface]}）",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": sheet[0], "width": sheet[1]},
        "price_per_m2": price,
        "density_kg_m3": DENSITY[kind],
        "surface": surface,
        "wear_class": wear_class,
        "wear_layer_mm": wear_layer,
        "moisture_pct": moisture,
    }


def _plank_size(rng: random.Random, key: str, spec: Mapping[str, Any]) -> tuple[float, float]:
    width = float(rng.randrange(spec["width"][0] // 10, spec["width"][1] // 10 + 1) * 10)
    if "ratio" in spec:
        ratio = round(rng.uniform(spec["ratio"][0], spec["ratio"][1]), 1)
        length = float(int(round(width * ratio / 10.0)) * 10)
    else:
        length = float(rng.randrange(spec["length"][0] // 50, spec["length"][1] // 50 + 1) * 50)
    return length, width


def _item(
    rng: random.Random,
    key: str,
    label: str,
    spec: Mapping[str, Any],
    material: Mapping[str, Any],
) -> dict[str, Any]:
    length, width = _plank_size(rng, key, spec)
    coverage = round(rng.uniform(spec["coverage"][0], spec["coverage"][1]), 1)
    nominal_waste = float(CATEGORY_SPEC[key]["waste"])
    waste = round(nominal_waste + rng.uniform(-0.01, 0.01), 3)
    joint = str(CATEGORY_SPEC[key]["joint"])
    pattern = str(CATEGORY_SPEC[key]["pattern"])
    thickness = float(material["thickness"])
    dims = joint_dimensions(joint, thickness)

    angle = 0.0
    if pattern == "herringbone":
        angle = 45.0
    elif pattern == "chevron":
        angle = 45.0 if rng.getrandbits(1) else 60.0

    nosing = 0.0
    grooves = 0
    spacing = 0.0
    if key == "stair_tread":
        nosing = round(rng.uniform(25.0, 35.0), 1)
        grooves = rng.randint(2, 4)
        spacing = round(rng.uniform(40.0, 70.0), 1)

    return {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": rng.randint(1, 2),
        "coverage_m2": coverage,
        "plank_length_mm": length,
        "plank_width_mm": width,
        "waste_rate": waste,
        "length_tolerance_mm": round(rng.uniform(0.2, 0.4), 2),
        "width_tolerance_mm": round(rng.uniform(0.1, 0.25), 2),
        "thickness_tolerance_mm": round(rng.uniform(0.05, 0.15), 2),
        "warpage_mm": round(rng.uniform(0.2, 0.4), 2),
        "tongue_width_mm": dims["tongue_width_mm"],
        "tongue_thickness_mm": dims["tongue_thickness_mm"],
        "groove_depth_mm": dims["groove_depth_mm"],
        "click_depth_mm": dims["click_depth_mm"],
        "click_angle_deg": dims["click_angle_deg"],
        "pattern_angle_deg": angle,
        "nosing_mm": nosing,
        "anti_slip_grooves": grooves,
        "groove_spacing_mm": spacing,
    }


def _design(rng: random.Random, label: str, ordinal: int, material: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract": "design.flooring@1.0.0",
        "vertical": "flooring",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "saw_kerf_mm": round(rng.uniform(2.2, 3.8), 1),
            "sheet_spacing_mm": round(rng.uniform(3.0, 15.0), 1),
            "trim_mm": 10.0,
            "edge_band_thickness_mm": float(rng.choice((0.8, 1.0, 1.5, 2.0))),
            "cut_speed_m_per_min": 12.0,
            "groove_speed_m_per_min": 18.0,
            "edge_band_speed_m_per_min": 12.0,
            "uv_m2_per_hour": 30.0,
            "chamfer_speed_m_per_min": 15.0,
            "install_m2_per_hour": 8.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 85.0,
            "underlay_per_m2": 9.0,
            "glue_per_kg": 28.0,
            "skirting_per_m": 12.0,
            "transition_per_m": 15.0,
            "uv_per_m2": 18.0,
            "setup_per_item": 20.0,
            "overhead_rate": 0.1,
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
    rng = random.Random(f"product-forge/flooring/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    category = CATEGORY_SPEC[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        kind, surface = rng.choice(category["kinds"])
        thickness = float(rng.choice(category["thicknesses"]))
        if surface == "wear_layer":
            wear_class = str(rng.choice(("AC3", "AC4") if kind == "spc" else ("AC3", "AC4", "AC5")))
        else:
            wear_class = str(rng.choice(("AC3", "AC4", "AC5")))
        low, high = MOISTURE_BAND[kind]
        moisture = round(rng.uniform(low + 0.4, high - 0.4), 1)
        material = _material(kind, thickness, surface, wear_class, spec["sheet"], moisture)
        item = _item(rng, key, label, spec, material)
        design = _design(rng, label, ordinal, material, item)
        ok, reason = design_passes(design)
        if ok:
            return (f"flooring-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    item = design["items"][0]
    label = dict(CATEGORIES).get(str(item.get("category", "")), "地板单件")
    return {"category": label, "size": f"{float(item['plank_length_mm']):g}×{float(item['plank_width_mm']):g}"}
