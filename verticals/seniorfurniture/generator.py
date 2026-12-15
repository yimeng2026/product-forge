"""养老家具规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import (
    ALLOWED_THICKNESS,
    ALUMINUM_E,
    CATEGORY_SPEC,
    DEFLECTION_DIVISOR,
    DENSITY,
    HANDRAIL_POINT_LOAD_N,
    HANDRAIL_TUBES,
    KICK_PROFILE_THICKNESS,
    DesignError,
    shelf_capacity,
    tube_inertia_mm4,
)
from .process import SeniorFurnitureProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80
_MIN_DOOR_HEIGHT = 150.0

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("senior_wardrobe", "适老衣柜"),
    ("bedside_cabinet", "床头柜"),
    ("dining_table", "餐桌"),
    ("bathroom_cabinet", "浴室柜"),
    ("storage_cabinet", "储物柜"),
    ("tv_cabinet", "电视柜"),
    ("console", "玄关柜"),
    ("nursing_station", "护理台"),
    ("bathing_cabinet", "助浴柜"),
    ("handrail_cabinet", "扶手柜"),
)

# 外形窗口（mm）、数量范围与（层板、门、抽屉）组合。
SPECS: dict[str, dict[str, Any]] = {
    "senior_wardrobe": dict(w=(800, 1200), d=(550, 650), h=(1800, 2100), qty=(1, 3), combos=((2, 2, 0), (3, 2, 0), (4, 2, 0))),
    "bedside_cabinet": dict(w=(450, 600), d=(400, 480), h=(470, 530), qty=(1, 6), combos=((0, 0, 1), (0, 0, 2), (1, 1, 1), (0, 1, 1))),
    "dining_table": dict(w=(1200, 1800), d=(800, 900), h=(750, 760), qty=(1, 4), combos=()),
    "bathroom_cabinet": dict(w=(700, 1000), d=(480, 550), h=(805, 835), qty=(1, 3), combos=((0, 2, 0), (1, 2, 0))),
    "storage_cabinet": dict(w=(800, 1200), d=(400, 500), h=(1200, 2000), qty=(1, 3), combos=((3, 2, 0), (4, 2, 0), (5, 2, 0), (3, 2, 2), (4, 2, 1))),
    "tv_cabinet": dict(w=(1200, 1800), d=(400, 450), h=(450, 600), qty=(1, 3), combos=((1, 2, 0), (2, 3, 0), (1, 2, 1))),
    "console": dict(w=(900, 1200), d=(350, 400), h=(860, 890), qty=(1, 3), combos=((1, 2, 0), (2, 2, 0), (1, 2, 1))),
    "nursing_station": dict(w=(1200, 1800), d=(600, 700), h=(790, 815), qty=(1, 2), combos=((1, 2, 0), (2, 2, 1), (1, 2, 2))),
    "bathing_cabinet": dict(w=(900, 1200), d=(550, 650), h=(805, 835), qty=(1, 2), combos=((1, 2, 0),)),
    "handrail_cabinet": dict(w=(900, 1500), d=(400, 450), h=(600, 720), qty=(1, 3), combos=((1, 2, 0), (2, 2, 0), (1, 2, 1))),
}

BOARD_LABEL = {"eco_board": "E0 环保板", "moisture_board": "E0 防潮板"}
BOARD_PRICE = {"eco_board": 128.0, "moisture_board": 156.0}
STONE_PRICE = {12.0: 680.0, 20.0: 880.0}
RAIL_PRICE = 68.0
KICK_PRICE = 32.0
SHELF_LOAD_CHOICES = (5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0)

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "seniorfurniture-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = SeniorFurnitureProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _dimension(rng: random.Random, band: tuple[float, float]) -> float:
    low, high = int(band[0]) // 10, int(band[1]) // 10
    return float(rng.randrange(low, high + 1) * 10)


def _board_material(kind: str, thickness: float, finish: str) -> dict[str, Any]:
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{BOARD_LABEL[kind]} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": round(BOARD_PRICE[kind] * (0.8 + 0.4 * thickness / 18.0), 1),
        "density_kg_m3": DENSITY[kind],
        "finish": finish,
        "emission_grade": "E0",
    }


def _stone_material(thickness: float) -> dict[str, Any]:
    return {
        "id": f"solid_surface-{thickness:g}",
        "name": f"人造石台面 {thickness:g} mm",
        "kind": "solid_surface",
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": STONE_PRICE[thickness],
        "density_kg_m3": DENSITY["solid_surface"],
        "finish": "polished",
        "emission_grade": "none",
    }


def _rail_material(diameter: float) -> dict[str, Any]:
    wall = HANDRAIL_TUBES[diameter]
    return {
        "id": f"aluminum-rail-{diameter:g}",
        "name": f"铝合金扶手型材 ⌀{diameter:g}×{wall:g}",
        "kind": "aluminum",
        "thickness": wall,
        "price_per_m": round(RAIL_PRICE * (0.9 + 0.3 * diameter / 35.0), 1),
        "density_kg_m3": DENSITY["aluminum"],
        "finish": "anodized",
        "emission_grade": "none",
    }


def _kick_material() -> dict[str, Any]:
    return {
        "id": f"aluminum-kick-{KICK_PROFILE_THICKNESS:g}",
        "name": f"铝合金踢脚条 100×{KICK_PROFILE_THICKNESS:g}",
        "kind": "aluminum",
        "thickness": KICK_PROFILE_THICKNESS,
        "price_per_m": KICK_PRICE,
        "density_kg_m3": DENSITY["aluminum"],
        "finish": "anodized",
        "emission_grade": "none",
    }


def _max_span(diameter: float) -> float:
    """按 L/200 挠度限值反算扶手最大跨距（mm）。"""
    inertia = tube_inertia_mm4(diameter, HANDRAIL_TUBES[diameter])
    return math.sqrt(48.0 * ALUMINUM_E * inertia / (DEFLECTION_DIVISOR * HANDRAIL_POINT_LOAD_N))


def _compose(rng: random.Random, key: str, label: str, ordinal: int) -> dict[str, Any] | None:
    spec = SPECS[key]
    category_spec = CATEGORY_SPEC[key]
    structure = str(category_spec["structure"])

    kind = "moisture_board" if category_spec["wet"] else str(rng.choice(("eco_board", "moisture_board")))
    thickness = float(rng.choice(ALLOWED_THICKNESS[kind]))
    finish = str(rng.choice(("melamine", "hpl")))
    board = _board_material(kind, thickness, finish)

    width = _dimension(rng, spec["w"])
    depth = _dimension(rng, spec["d"])
    height = _dimension(rng, spec["h"])
    quantity = rng.randint(*spec["qty"])

    materials: list[dict[str, Any]] = [board]
    top_material: dict[str, Any] | None = None
    if str(category_spec["top"]) != "none":
        want = str(category_spec["top"])
        if want == "any":
            want = str(rng.choice(("board", "stone")))
        if want == "board":
            top_kind = "moisture_board" if category_spec["wet"] else kind
            top_material = _board_material(top_kind, float(rng.choice(ALLOWED_THICKNESS[top_kind])), finish)
        else:
            top_material = _stone_material(float(rng.choice(ALLOWED_THICKNESS["solid_surface"])))
        if top_material["id"] != board["id"]:
            materials.append(top_material)

    exposed_thickness = min(
        [thickness] + ([top_material["thickness"]] if top_material is not None else [])
    )
    corner_radius = round(rng.uniform(10.0, exposed_thickness), 1)

    item: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": board["id"],
        "quantity": quantity,
        "width_mm": width,
        "depth_mm": depth,
        "height_mm": height,
        "corner_radius_mm": corner_radius,
    }
    if top_material is not None:
        item["top_material"] = top_material["id"]
        item["top_front_radius_mm"] = float(rng.choice((15.0, 20.0, 25.0)))
        item["top_joint_count"] = 0

    if structure == "carcass":
        shelf_count, door_count, drawer_count = (int(value) for value in rng.choice(spec["combos"]))
        use_legs = bool(rng.getrandbits(1)) and not category_spec["handrail"]
        if use_legs:
            item["floor_clearance_mm"] = float(rng.choice((110.0, 120.0, 150.0)))
        else:
            item["plinth_recess_mm"] = round(rng.uniform(30.0, 50.0), 1)
            if bool(rng.getrandbits(1)):
                kick = _kick_material()
                materials.append(kick)
                item["kick_material"] = kick["id"]
        item["shelf_count"] = shelf_count
        item["door_count"] = door_count
        item["drawer_count"] = drawer_count
        if door_count > 0:
            item["door_gap_mm"] = float(rng.choice((3.0, 3.5, 4.0, 4.5, 5.0, 5.0, 28.0)))
            item["hinge_count"] = 2
        if drawer_count > 0:
            item["drawer_gap_mm"] = float(rng.choice((2.0, 2.5, 3.0, 3.5, 4.0, 5.0)))
        if door_count + drawer_count > 0:
            item["handle_type"] = "d_handle"
            item["handle_length_mm"] = float(rng.choice((120.0, 140.0, 160.0, 180.0, 200.0)))
            item["opening_force_n"] = float(rng.choice((8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 22.0)))
        if shelf_count > 0:
            capacity = shelf_capacity(kind, thickness)
            choices = [value for value in SHELF_LOAD_CHOICES if capacity > 0 and value <= capacity]
            item["shelf_load_kg"] = float(rng.choice(choices)) if choices else round(capacity * 0.8, 1)
        if category_spec["wet"]:
            item["backsplash_height_mm"] = float(rng.choice((50.0, 60.0, 80.0)))
            item["drain_hole_diameter_mm"] = float(rng.choice((35.0, 40.0, 45.0, 50.0)))
        if category_spec["cable"]:
            item["cable_hole_diameter_mm"] = float(rng.choice((60.0, 65.0, 70.0, 80.0)))
        if category_spec["handrail"]:
            diameter = float(rng.choice(sorted(HANDRAIL_TUBES)))
            rail = _rail_material(diameter)
            materials.append(rail)
            item["handrail_material"] = rail["id"]
            low = max(800.0, height + 60.0)
            item["handrail"] = {
                "height_mm": float(rng.randrange(int(low) // 10, 900 // 10 + 1) * 10),
                "diameter_mm": diameter,
                "wall_gap_mm": round(rng.uniform(36.0, 44.0), 1),
                "support_count": max(2, int(math.ceil(width / (0.9 * _max_span(diameter)))) + 1),
                "continuous": True,
                "rated_load_kn": float(rng.choice((1.0, 1.2, 1.5))),
            }
    else:
        top_thickness = top_material["thickness"] if top_material is not None else thickness
        apron = float(rng.choice((40.0, 45.0, 50.0, 55.0, 60.0)))
        limit = height - top_thickness - 682.0
        if apron > limit:
            apron = round(limit, 1)
        if apron < 40.0:
            return None
        item["apron_height_mm"] = apron
        item["leg_width_mm"] = float(rng.choice((60.0, 70.0, 80.0, 90.0)))

    design = {
        "contract": "design.seniorfurniture@1.0.0",
        "vertical": "seniorfurniture",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "saw_kerf_mm": round(rng.uniform(2.6, 3.8), 1),
            "sheet_spacing_mm": round(rng.uniform(3.0, 14.0), 1),
            "trim_mm": 10.0,
            "edge_band_thickness_mm": float(rng.choice((0.8, 1.0, 1.5, 2.0))),
            "cut_speed_m_per_min": 12.0,
            "edge_band_speed_m_per_min": 15.0,
            "cnc_seconds_per_hole": 8.0,
            "assembly_minutes_per_part": 6.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 95.0,
            "hinge_price": 9.0,
            "slide_price": 38.0,
            "handle_price": 16.0,
            "bracket_price": 28.0,
            "setup_per_item": 35.0,
            "overhead_rate": 0.1,
            "margin_rate": 0.15,
            "tax_rate": 0.13,
        },
        "materials": materials,
        "items": [item],
    }
    return _finalize(design)


def _finalize(design: dict[str, Any]) -> dict[str, Any] | None:
    """按真实工艺引擎回填铰链数，并挡掉门板过矮的组合。"""
    try:
        items = SeniorFurnitureProcessEngine().process(design)
    except DesignError:
        return None
    item = items[0]
    if item.door_count > 0:
        if item.door_height < _MIN_DOOR_HEIGHT:
            return None
        design["items"][0]["hinge_count"] = item.required_hinges
    return design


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
    rng = random.Random(f"product-forge/seniorfurniture/{seed}/{key}/{ordinal}")
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        design = _compose(rng, key, label, ordinal)
        if design is None:
            last_error = "组合无法分解为可加工部件"
            continue
        ok, reason = design_passes(design)
        if ok:
            return (f"seniorfurniture-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    item = design["items"][0]
    label = dict(CATEGORIES).get(str(item.get("category", "")), "养老家具单件")
    return {
        "category": label,
        "size": f"{float(item['width_mm']):g}×{float(item['height_mm']):g}",
    }
