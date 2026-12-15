"""木门/定制门规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import CLASS_THICKNESS, DENSITY, DesignError
from .process import WoodDoorProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("swing_door", "平开门"),
    ("sliding_door", "推拉门"),
    ("folding_door", "折叠门"),
    ("fire_door", "防火门"),
    ("entry_door", "入户门"),
    ("cabinet_door", "橱柜门"),
    ("wardrobe_door", "衣柜门"),
    ("louver_door", "百叶门"),
    ("glass_door", "玻璃门"),
    ("door_frame", "门套"),
)

PRICE_BY_KIND = {"solid_wood": 680.0, "plywood": 320.0, "mdf": 220.0, "veneer": 260.0, "fireboard": 380.0}
LABEL_BY_KIND = {"solid_wood": "实木", "plywood": "多层板", "mdf": "MDF", "veneer": "饰面板", "fireboard": "防火板"}

ALL_SIDES = ("left", "right", "top", "bottom")
SIDE_BY_CLASS = {"leaf": ("left", "right"), "cabinet": ALL_SIDES, "frame": ("left", "right")}

# w/h：洞口或门板宽高；kinds：材料；thick：门厚窗口；hinged/lock/roller/glass/core/louver/frame：结构特征
SPECS: dict[str, dict[str, Any]] = {
    "swing_door": dict(w=(700, 1000), h=(2000, 2200), kinds=("plywood", "veneer", "mdf"), thick=(40.0, 45.0), hinged=True, lock=True, qty=(1, 4)),
    "sliding_door": dict(w=(700, 1100), h=(2000, 2300), kinds=("mdf", "plywood"), thick=(40.0, 45.0), roller=True, qty=(1, 4)),
    "folding_door": dict(w=(400, 650), h=(2000, 2200), kinds=("mdf", "plywood"), thick=(35.0, 40.0), hinged=True, double=True, qty=(2, 6)),
    "fire_door": dict(w=(800, 1000), h=(2000, 2200), kinds=("fireboard",), thick=(45.0,), hinged=True, lock=True, core=True, qty=(1, 4)),
    "entry_door": dict(w=(900, 1100), h=(2000, 2200), kinds=("solid_wood", "plywood"), thick=(45.0,), hinged=True, lock=True, sides=ALL_SIDES, qty=(1, 2)),
    "cabinet_door": dict(w=(300, 600), h=(400, 720), kinds=("mdf", "veneer", "plywood"), thick=(18.0, 20.0), hinged=True, qty=(2, 8), cls="cabinet"),
    "wardrobe_door": dict(w=(400, 600), h=(1800, 2200), kinds=("mdf", "plywood"), thick=(20.0,), roller=True, qty=(2, 4), cls="cabinet"),
    "louver_door": dict(w=(600, 900), h=(1800, 2200), kinds=("plywood", "mdf"), thick=(35.0, 40.0), hinged=True, louver=True, qty=(1, 3)),
    "glass_door": dict(w=(600, 900), h=(1800, 2200), kinds=("plywood", "mdf"), thick=(40.0, 45.0), hinged=True, glass=True, qty=(1, 3)),
    "door_frame": dict(w=(600, 1000), h=(2000, 2200), kinds=("solid_wood", "plywood"), thick=(18.0, 20.0, 22.0, 25.0), frame=True, qty=(1, 4)),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "wooddoor-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = WoodDoorProcessEngine().process(design)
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
    label = LABEL_BY_KIND[kind]
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{label} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": PRICE_BY_KIND[kind],
        "density_kg_m3": DENSITY[kind],
    }


def _required_hinges(height: float) -> int:
    return 4 if height >= 2000 else 3 if height >= 1500 else 2


def _glass(rng: random.Random, width: float, height: float) -> dict[str, Any]:
    glass_width = max(200.0, round(width * rng.uniform(0.48, 0.56) / 10.0) * 10.0)
    glass_height = max(300.0, round(height * rng.uniform(0.42, 0.52) / 10.0) * 10.0)
    glass_width = min(glass_width, width - 200.0)
    glass_height = min(glass_height, height - 360.0)
    return {"thickness_mm": float(rng.choice([8.0, 10.0])), "width_mm": glass_width, "height_mm": glass_height}


def _core(rng: random.Random, thickness: float) -> dict[str, Any]:
    return {
        "kind": rng.choice(["perlite", "fireboard"]),
        "thickness_mm": round(thickness - 8.0, 1),
        "density_kg_m3": float(rng.randrange(320, 451, 10)),
    }


def _louver(rng: random.Random, width: float, height: float) -> dict[str, Any]:
    pitch = float(rng.choice([40.0, 45.0, 50.0, 55.0, 60.0]))
    slot_width = float(rng.choice([8.0, 9.0, 10.0, 12.0]))
    slot_length = round((width - 120.0) / 10.0) * 10.0
    max_count = int((height - 200.0 - slot_width) // pitch) + 1
    count = max(6, min(rng.randint(12, 20), max_count))
    return {"slat_count": count, "slot_width_mm": slot_width, "slot_pitch_mm": pitch, "slot_length_mm": slot_length}


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], material: Mapping[str, Any]) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    thickness = float(material["thickness"])
    cls = spec.get("cls", "frame" if spec.get("frame") else "leaf")
    sides = spec.get("sides", SIDE_BY_CLASS[cls])

    hinge_count = _required_hinges(height) if spec.get("hinged") else 0
    lock_count = 1 if spec.get("lock") else 0
    roller_count = 4 if spec.get("roller") else 0

    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "height_mm": height,
        "edge_band_mm": float(rng.choice([0.8, 1.0, 1.2, 1.5, 2.0])),
        "edge_sides": list(sides),
        "hinge_count": hinge_count,
        "lock_count": lock_count,
        "roller_count": roller_count,
    }
    if lock_count:
        raw["handle_height_mm"] = float(rng.randrange(950, 1051, 10))
    if spec.get("frame"):
        raw["frame_width_mm"] = float(rng.randrange(60, 101, 5))
    if spec.get("glass"):
        raw["glass"] = _glass(rng, width, height)
    if spec.get("core"):
        raw["core"] = _core(rng, thickness)
    if spec.get("louver"):
        raw["louver"] = _louver(rng, width, height)
    return raw


def _design(rng: random.Random, label: str, ordinal: int, material: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    fire = item["category"] == "fire_door"
    return {
        "contract": "design.wooddoor@1.0.0",
        "vertical": "wooddoor",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "saw_kerf_mm": 3.2,
            "spacing_mm": round(rng.uniform(4.0, 12.0), 1),
            "trim_mm": 10.0,
            "door_gap_mm": round(rng.uniform(2.0, 3.0) if fire else rng.uniform(2.5, 4.0), 1),
            "edge_trim_mm": round(rng.uniform(0.8, 1.5), 1),
            "cut_speed_m_per_min": 12.0,
            "cnc_speed_m_per_min": 4.0,
            "drill_minutes_per_hole": 0.4,
            "edge_band_m_per_min": 6.0,
            "paint_m2_per_hour": 12.0,
            "assembly_minutes_per_item": 6.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 90.0,
            "edge_band_per_m": 3.5,
            "hinge_price": 6.0,
            "lock_price": 45.0,
            "roller_price": 8.0,
            "paint_per_m2": 38.0,
            "setup_per_item": 12.0,
            "overhead_rate": 0.1,
            "margin_rate": 0.16,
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
    rng = random.Random(f"product-forge/wooddoor/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        material = _material(rng, spec)
        item = _item(rng, key, label, spec, material)
        design = _design(rng, label, ordinal, material, item)
        ok, reason = design_passes(design)
        if ok:
            return (f"wooddoor-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    label = {"swing_door": "平开门", "sliding_door": "推拉门", "folding_door": "折叠门", "fire_door": "防火门", "entry_door": "入户门", "cabinet_door": "橱柜门", "wardrobe_door": "衣柜门", "louver_door": "百叶门", "glass_door": "玻璃门", "door_frame": "门套"}.get(
        str(items[0].get("category", "")), "门件"
    )
    return {"category": label, "size": f"{width:g}×{height:g}"}
