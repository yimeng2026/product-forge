"""酒店家具规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import (
    DENSITY,
    FIRE_RATINGS,
    Rack,
    DesignError,
    door_height,
    drawer_depth,
    required_hinge_count,
    side_height,
)
from .process import HospitalityFurnitureProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("wardrobe", "客房衣柜"),
    ("nightstand", "床头柜"),
    ("desk", "书桌"),
    ("tv_cabinet", "电视柜"),
    ("luggage_rack", "行李架"),
    ("minibar", "迷你吧"),
    ("vanity", "洗手台"),
    ("sideboard", "餐边柜"),
    ("console", "玄关柜"),
    ("wine_cabinet", "酒柜"),
)

LABEL_BY_KIND = {
    "fr_board": "阻燃板",
    "hpl": "防火板 HPL",
    "veneer": "木饰面",
    "solid_surface": "人造石",
    "stainless": "不锈钢管",
}
PRICE_BY_KIND = {
    "fr_board": 175.0,
    "hpl": 245.0,
    "veneer": 95.0,
    "solid_surface": 680.0,
    "stainless": 380.0,
}
ABRASION_MIN = {
    "wardrobe": 4000,
    "nightstand": 4000,
    "desk": 6000,
    "tv_cabinet": 6000,
    "luggage_rack": 3000,
    "minibar": 4000,
    "vanity": 6000,
    "sideboard": 6000,
    "console": 6000,
    "wine_cabinet": 4000,
}
STAIN_MIN = {
    "wardrobe": 3,
    "nightstand": 4,
    "desk": 4,
    "tv_cabinet": 4,
    "luggage_rack": 3,
    "minibar": 4,
    "vanity": 4,
    "sideboard": 4,
    "console": 4,
    "wine_cabinet": 3,
}

# w/h/d：外形窗口；shelf/doors/drawers：数量范围；top：台面类型（none/top/solid）；qty：每款数量
SPECS: dict[str, dict[str, Any]] = {
    "wardrobe": dict(w=(900, 1200), h=(1900, 2200), d=(550, 600), shelf=(1, 3), doors=(2, 4), drawers=(0, 0), top="none", qty=(1, 3)),
    "nightstand": dict(w=(450, 600), h=(500, 650), d=(400, 450), shelf=(1, 2), doors=(1, 2), drawers=(0, 1), top="top", qty=(2, 4)),
    "desk": dict(w=(1000, 1400), h=(720, 760), d=(550, 700), shelf=(0, 0), doors=(0, 1), drawers=(0, 1), top="top", qty=(1, 2)),
    "tv_cabinet": dict(w=(1200, 1800), h=(450, 600), d=(400, 500), shelf=(1, 2), doors=(2, 3), drawers=(0, 1), top="top", qty=(1, 2)),
    "luggage_rack": dict(w=(800, 1000), h=(400, 700), d=(450, 600), shelf=(0, 0), doors=(0, 0), drawers=(0, 0), top="none", qty=(2, 4)),
    "minibar": dict(w=(500, 600), h=(800, 900), d=(450, 500), shelf=(1, 2), doors=(1, 2), drawers=(0, 0), top="top", qty=(1, 2)),
    "vanity": dict(w=(800, 1200), h=(800, 850), d=(550, 600), shelf=(1, 2), doors=(2, 2), drawers=(0, 0), top="solid", qty=(1, 2)),
    "sideboard": dict(w=(1200, 1800), h=(800, 900), d=(420, 500), shelf=(1, 2), doors=(2, 3), drawers=(0, 1), top="top", qty=(1, 2)),
    "console": dict(w=(900, 1200), h=(800, 900), d=(350, 420), shelf=(1, 2), doors=(2, 2), drawers=(0, 1), top="top", qty=(1, 2)),
    "wine_cabinet": dict(w=(600, 900), h=(1500, 1800), d=(550, 600), shelf=(0, 0), doors=(2, 2), drawers=(0, 0), top="none", qty=(1, 2)),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "hospitalityfurniture-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = HospitalityFurnitureProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(kind: str, thickness: float) -> dict[str, Any]:
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{LABEL_BY_KIND[kind]} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": PRICE_BY_KIND[kind],
        "density_kg_m3": DENSITY[kind],
        "fire_rating": FIRE_RATINGS[kind],
    }


def _basin(width: float, depth: float, rng: random.Random) -> dict[str, Any]:
    basin_width = min(480.0, width - 160.0)
    basin_height = min(340.0, depth - 160.0)
    while basin_width * basin_height > 0.32 * width * depth:
        basin_width -= 20.0
        if basin_width < 360.0:
            basin_height -= 20.0
    return {
        "backsplash_height_mm": float(rng.choice([60.0, 80.0, 100.0])),
        "basin_width_mm": basin_width,
        "basin_height_mm": basin_height,
        "basin_setback_mm": 80.0,
    }


def _rack(width: float, wall: float) -> dict[str, Any]:
    span = width - 120.0
    for diameter in (30.0, 25.0):
        rack = Rack(diameter, wall, 2, span, 1.0)
        if rack.capacity_kg >= 70.0:
            rated = max(50.0, math.floor(0.55 * rack.capacity_kg / 5.0) * 5.0)
            rated = min(rated, 120.0)
            return {
                "tube_diameter_mm": diameter,
                "tube_wall_mm": wall,
                "rated_load_kg": rated,
                "tube_count": 2,
            }
    return {"tube_diameter_mm": 32.0, "tube_wall_mm": wall, "rated_load_kg": 50.0, "tube_count": 2}


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], materials: dict[str, dict[str, Any]]) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    depth = float(rng.randrange(spec["d"][0] // 10, spec["d"][1] // 10 + 1) * 10)
    body = materials["body"]
    door = materials["door"]
    top = materials.get("top")
    steel = materials.get("steel")

    shelf_count = rng.randint(*spec["shelf"])
    door_count = rng.randint(*spec["doors"])
    drawer_count = rng.randint(*spec["drawers"])
    ground_clearance = float(rng.choice([100.0, 110.0, 120.0]))
    top_thickness = float(top["thickness"]) if top is not None else float(body["thickness"])
    side = side_height(height, ground_clearance, top_thickness)
    height_door = door_height(side)
    hinge_count = door_count * required_hinge_count(key, height_door)
    slide_length = float(math.ceil(drawer_depth(depth) / 50.0) * 50.0) if drawer_count else 0.0
    abrasion_min = ABRASION_MIN[key]
    stain_min = STAIN_MIN[key]

    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "height_mm": height,
        "depth_mm": depth,
        "body": body["id"],
        "door": door["id"],
        "veneer": materials["veneer"]["id"],
        "shelf_count": shelf_count,
        "door_count": door_count,
        "drawer_count": drawer_count,
        "veneer_faces": "both",
        "edge_band_mm": float(rng.choice([1.0, 2.0])),
        "abrasion_cycles": abrasion_min + int(rng.choice([0, 500, 1000, 2000])),
        "stain_grade": min(5, stain_min + int(rng.choice([0, 1]))),
        "ground_clearance_mm": ground_clearance,
        "moisture_pad": bool(rng.getrandbits(1)),
        "moisture_class": "W2" if key == "vanity" else str(rng.choice(["W1", "W2", "W3"])),
        "hardware": {
            "hinge_count": hinge_count,
            "handle_pitch_mm": int(rng.choice([128, 160])),
            "slide_length_mm": slide_length,
        },
    }
    if top is not None:
        raw["top"] = top["id"]
    if steel is not None:
        raw["steel"] = steel["id"]
    if key == "vanity":
        raw["countertop"] = _basin(width, depth, rng)
    if key == "luggage_rack":
        raw["rack"] = _rack(width, float(steel["thickness"]))
    if key == "wine_cabinet":
        rows = int(rng.choice([3, 4, 5]))
        raw["wine"] = {"rack_rows": rows, "bottle_capacity": rows * 4, "glass_door": True}
    return raw


def _design(label: str, ordinal: int, materials: list[dict[str, Any]], item: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    return {
        "contract": "design.hospitalityfurniture@1.0.0",
        "vertical": "hospitalityfurniture",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "saw_kerf_mm": round(rng.uniform(3.0, 3.6), 1),
            "sheet_spacing_mm": round(rng.uniform(4.0, 12.0), 1),
            "trim_mm": 10.0,
            "door_gap_mm": round(rng.uniform(2.0, 2.8), 1),
            "cut_speed_m_per_min": 14.0,
            "edge_m_per_min": 6.0,
            "cnc_minutes_per_hole": 0.4,
            "laminate_m2_per_hour": 12.0,
            "paint_m2_per_hour": 10.0,
            "assembly_minutes_per_item": 25.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 110.0,
            "edge_band_per_m": 4.5,
            "hinge_price": 9.0,
            "slide_price": 22.0,
            "handle_price": 15.0,
            "paint_per_m2": 45.0,
            "glass_per_m2": 180.0,
            "stainless_per_kg": 48.0,
            "setup_per_item": 35.0,
            "overhead_rate": 0.1,
            "margin_rate": 0.16,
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
    rng = random.Random(f"product-forge/hospitalityfurniture/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        body = _material(str(rng.choice(["fr_board", "hpl"])), float(rng.choice([18.0, 25.0])))
        door = _material(str(rng.choice(["fr_board", "hpl"])), float(rng.choice([18.0, 25.0])))
        veneer = _material("veneer", 0.6)
        materials: dict[str, dict[str, Any]] = {"body": body, "door": door, "veneer": veneer}
        if spec["top"] == "top":
            kind = str(rng.choice(["solid_surface", "hpl", "fr_board"]))
            thickness = float(rng.choice([12.0, 20.0])) if kind == "solid_surface" else float(rng.choice([18.0, 25.0]))
            materials["top"] = _material(kind, thickness)
        elif spec["top"] == "solid":
            materials["top"] = _material("solid_surface", float(rng.choice([12.0, 20.0])))
        if key == "luggage_rack":
            materials["steel"] = _material("stainless", float(rng.choice([1.0, 1.2])))

        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()
        for material in materials.values():
            if material["id"] in seen:
                continue
            seen.add(material["id"])
            ordered.append(material)

        item = _item(rng, key, label, spec, materials)
        design = _design(label, ordinal, ordered, item, rng)
        ok, reason = design_passes(design)
        if ok:
            return (f"hospitalityfurniture-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str = "") -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    label = dict(CATEGORIES).get(str(items[0].get("category", "")), "酒店家具")
    return {"category": label, "size": f"{width:g}×{height:g}"}
