"""办公家具规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import (
    BOARD_THICKNESS,
    CATEGORY_SPEC,
    DENSITY,
    STEEL_THICKNESS,
    DesignError,
    required_cable_holes,
    required_hinges,
    required_screen_modules,
    shelf_capacity,
)
from .process import OfficeFurnitureProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("office_desk", "办公桌"),
    ("workstation", "工作站"),
    ("screen", "屏风"),
    ("file_cabinet", "文件柜"),
    ("meeting_table", "会议桌"),
    ("training_table", "培训桌"),
    ("reception_desk", "接待台"),
    ("storage_cabinet", "储物柜"),
    ("height_adjustable_desk", "升降桌"),
    ("executive_desk", "主管桌"),
)

# 外形窗口（mm）、数量范围、柜类层板/抽屉、工作站屏风高。
SPECS: dict[str, dict[str, Any]] = {
    "office_desk": dict(w=(1200, 1800), d=(600, 800), h=(720, 750), qty=(1, 4)),
    "workstation": dict(w=(1200, 1800), d=(600, 800), h=(720, 750), screen_h=(350, 500), qty=(1, 3)),
    "screen": dict(w=(1200, 3600), d=(80, 120), h=(1100, 1800), qty=(1, 3)),
    "file_cabinet": dict(w=(400, 900), d=(400, 600), h=(900, 1800), shelves=(2, 4), drawers=(0, 2), qty=(1, 3)),
    "meeting_table": dict(w=(1800, 2400), d=(900, 1150), h=(720, 750), qty=(1, 2)),
    "training_table": dict(w=(1200, 1600), d=(500, 700), h=(720, 750), qty=(2, 6)),
    "reception_desk": dict(w=(1400, 2200), d=(600, 800), h=(720, 750), qty=(1, 2)),
    "storage_cabinet": dict(w=(600, 1200), d=(400, 600), h=(1200, 2000), shelves=(3, 5), drawers=(0, 2), qty=(1, 3)),
    "height_adjustable_desk": dict(w=(1200, 1800), d=(600, 800), h=(720, 750), qty=(1, 2)),
    "executive_desk": dict(w=(1600, 2400), d=(800, 1000), h=(720, 750), qty=(1, 2)),
}

BOARD_LABEL = {"melamine": "三聚氰胺板", "hpl": "防火板"}
BOARD_FINISH = {"melamine": "melamine", "hpl": "hpl"}
BOARD_PRICE = {"melamine": 118.0, "hpl": 168.0}
STEEL_PRICE_PER_KG = 9.5
LOAD_CHOICES = (15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 55.0, 60.0, 65.0, 70.0, 75.0)

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "officefurniture-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = OfficeFurnitureProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _board_material(rng: random.Random, kind: str, thickness: float) -> dict[str, Any]:
    price = round(BOARD_PRICE[kind] * (0.8 + 0.5 * thickness / 18.0), 1)
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{BOARD_LABEL[kind]} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": price,
        "density_kg_m3": DENSITY[kind],
        "finish": BOARD_FINISH[kind],
        "fire_rating": "B1",
    }


def _steel_material(rng: random.Random, thickness: float) -> dict[str, Any]:
    return {
        "id": f"steel-{thickness:g}",
        "name": f"冷轧钢板 {thickness:g} mm",
        "kind": "steel",
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": round(STEEL_PRICE_PER_KG * thickness * 7.85, 1),
        "density_kg_m3": DENSITY["steel"],
        "finish": "powder",
        "fire_rating": "A2",
    }


def _aluminum_material(rng: random.Random) -> dict[str, Any]:
    return {
        "id": "aluminum-1.5",
        "name": "铝合金型材 1.5 mm",
        "kind": "aluminum",
        "thickness": 1.5,
        "price_per_m": round(rng.uniform(26.0, 42.0), 1),
        "mass_per_m": round(rng.uniform(1.4, 2.2), 2),
        "density_kg_m3": DENSITY["aluminum"],
        "finish": "anodized",
        "fire_rating": "A2",
    }


def _fabric_material(rng: random.Random) -> dict[str, Any]:
    return {
        "id": "fabric-1.0",
        "name": "阻燃布艺 1.0 mm",
        "kind": "fabric",
        "thickness": 1.0,
        "price_per_m2": round(rng.uniform(55.0, 130.0), 1),
        "density_kg_m3": DENSITY["fabric"],
        "finish": "none",
        "fire_rating": "B1",
    }


def _screen_group(width: float, height: float) -> dict[str, Any]:
    modules = required_screen_modules(width)
    module_width = float(int(math.ceil(width / modules / 10.0)) * 10)
    return {
        "width_mm": width,
        "height_mm": height,
        "module_width_mm": module_width,
        "module_count": modules,
    }


def _cable_group(rng: random.Random, width: float) -> dict[str, Any]:
    return {
        "holes": required_cable_holes(width),
        "diameter_mm": float(rng.choice((60, 65, 70, 75, 80))),
        "edge_margin_mm": round(rng.uniform(60.0, 120.0), 1),
    }


def _dimension(rng: random.Random, band: tuple[float, float]) -> float:
    low, high = int(band[0]) // 10, int(band[1]) // 10
    return float(rng.randrange(low, high + 1) * 10)


def _compose(rng: random.Random, key: str, label: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    spec = SPECS[key]
    structure = str(CATEGORY_SPEC[key]["structure"])

    extras: list[dict[str, Any]] = []
    if key == "file_cabinet":
        thickness = float(rng.choice(STEEL_THICKNESS))
        material = _steel_material(rng, thickness)
    else:
        kind = str(rng.choice(("melamine", "hpl")))
        thickness = float(rng.choice(BOARD_THICKNESS))
        material = _board_material(rng, kind, thickness)

    if structure in ("screen", "workstation"):
        extras = [_aluminum_material(rng), _fabric_material(rng)]

    width = _dimension(rng, spec["w"])
    depth = _dimension(rng, spec["d"])
    height = _dimension(rng, spec["h"])
    quantity = rng.randint(*spec["qty"])

    item: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": quantity,
        "width_mm": width,
        "depth_mm": depth,
        "height_mm": height,
        "corner_radius_mm": round(rng.uniform(2.5, 5.0), 1),
    }
    if extras:
        item["frame_material"] = extras[0]["id"]
        item["fabric_material"] = extras[1]["id"]

    if structure in ("desk", "workstation"):
        item["beam_height_mm"] = float(rng.choice((60, 70, 80)))
        item["cable"] = _cable_group(rng, width)
    if structure in ("screen", "workstation"):
        screen_height = height if structure == "screen" else _dimension(rng, spec["screen_h"])
        item["screen"] = _screen_group(width, screen_height)
    if structure == "cabinet":
        shelf_count = rng.randint(*spec["shelves"])
        capacity = shelf_capacity(material["kind"], thickness)
        candidates = [value for value in LOAD_CHOICES if capacity > 0 and value <= capacity]
        shelf_load = float(rng.choice(candidates)) if candidates else round(capacity * 0.8, 1)
        drawer_count = rng.randint(*spec["drawers"])
        drawer_depth = 0.0
        slide_length = 0.0
        if drawer_count > 0:
            drawer_depth = round(min(depth - 50.0, float(rng.choice((300, 350, 400, 450, 500)))), 1)
            slide_length = drawer_depth
        side_height = height - 2.0 * thickness
        item["shelf_count"] = shelf_count
        item["load"] = {"shelf_load_kg": max(shelf_load, 5.0), "open_drawers": 1, "counterweight_kg": 0.0}
        item["hardware"] = {
            "system_hole_spacing_mm": 32.0,
            "system_hole_offset_mm": 37.0,
            "system_hole_diameter_mm": 5.0,
            "hinge_count": required_hinges(side_height),
            "drawer_count": drawer_count,
            "drawer_depth_mm": drawer_depth,
            "slide_length_mm": slide_length,
        }
    if key == "height_adjustable_desk":
        pairs = [(stroke, low) for stroke in (450, 470, 490, 500) for low in (650, 660, 670, 680) if low + stroke >= 1150]
        stroke, low = rng.choice(pairs)
        item["lift"] = {
            "stroke_mm": float(stroke),
            "min_height_mm": float(low),
            "max_height_mm": float(low + stroke),
            "speed_mm_per_s": round(rng.uniform(25.0, 40.0), 1),
            "load_kg": round(rng.uniform(100.0, 140.0), 1),
        }

    return [material, *extras], item


def _design(rng: random.Random, label: str, ordinal: int, materials: list[dict[str, Any]], item: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract": "design.officefurniture@1.0.0",
        "vertical": "officefurniture",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "saw_kerf_mm": round(rng.uniform(2.8, 3.6), 1),
            "sheet_spacing_mm": round(rng.uniform(3.0, 15.0), 1),
            "trim_mm": 10.0,
            "edge_band_thickness_mm": float(rng.choice((0.8, 1.0, 1.5, 2.0))),
            "cut_speed_m_per_min": 12.0,
            "edge_band_speed_m_per_min": 15.0,
            "cnc_seconds_per_hole": 8.0,
            "bend_speed_m_per_min": 8.0,
            "paint_m2_per_hour": 22.0,
            "assembly_minutes_per_part": 6.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 90.0,
            "steel_per_kg": STEEL_PRICE_PER_KG,
            "paint_per_m2": 45.0,
            "hinge_price": 6.5,
            "slide_price": 22.0,
            "lock_price": 15.0,
            "cable_box_price": 18.0,
            "bracket_price": 35.0,
            "lift_set_price": 680.0,
            "setup_per_item": 30.0,
            "overhead_rate": 0.1,
            "margin_rate": 0.15,
            "tax_rate": 0.13,
        },
        "materials": materials,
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
    rng = random.Random(f"product-forge/officefurniture/{seed}/{key}/{ordinal}")
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        materials, item = _compose(rng, key, label)
        design = _design(rng, label, ordinal, materials, item)
        ok, reason = design_passes(design)
        if ok:
            return (f"officefurniture-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    item = design["items"][0]
    label = dict(CATEGORIES).get(str(item.get("category", "")), "办公家具单件")
    return {
        "category": label,
        "size": f"{float(item['width_mm']):g}×{float(item['height_mm']):g}",
    }
