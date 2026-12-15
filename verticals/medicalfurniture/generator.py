"""医疗家具规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。

每个候选先跑一遍工艺引擎拿到真实几何（门高、层板承载、台面承载、门板面积），再据此回填
铰链数、承载声明与通风孔数量，最后交给真实 ``RuleEngine`` 与本垂直规则包判定：
只有没有 error 级 FAIL 的规格才会被接受。
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import DENSITY, DesignError, FAUCET_GAP
from .process import MedicalFurnitureProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("nurse_station", "护士站"),
    ("treatment_cabinet", "治疗柜"),
    ("medicine_cabinet", "药品柜"),
    ("medical_record_cabinet", "病历柜"),
    ("bedside_cabinet", "床头柜"),
    ("scrub_sink_cabinet", "医用洗手池柜"),
    ("lab_bench", "检验台"),
    ("soiled_utility_cabinet", "污物柜"),
    ("linen_cabinet", "被服柜"),
    ("waiting_bench", "候诊台"),
)

_SHEET = {"length": 2440.0, "width": 1220.0}

# 材料目录：生成器只声明材料编号，其余属性来自这张表。
MATERIALS: dict[str, dict[str, Any]] = {
    "ab18": {
        "name": "抗菌防火板 18 mm",
        "kind": "antibacterial",
        "thickness": 18.0,
        "price_per_m2": 168.0,
        "finish": "antibacterial",
        "fire_rating": "B1",
        "antibacterial_rate": 99.5,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "ab25": {
        "name": "抗菌防火板 25 mm",
        "kind": "antibacterial",
        "thickness": 25.0,
        "price_per_m2": 215.0,
        "finish": "antibacterial",
        "fire_rating": "B1",
        "antibacterial_rate": 99.5,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "ss304-1.0": {
        "name": "304 不锈钢 1.0 mm",
        "kind": "ss304",
        "thickness": 1.0,
        "price_per_m2": 330.0,
        "finish": "brushed",
        "fire_rating": "A1",
        "antibacterial_rate": 99.9,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "ss304-1.2": {
        "name": "304 不锈钢 1.2 mm",
        "kind": "ss304",
        "thickness": 1.2,
        "price_per_m2": 365.0,
        "finish": "brushed",
        "fire_rating": "A1",
        "antibacterial_rate": 99.9,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "ss304-1.5": {
        "name": "304 不锈钢 1.5 mm",
        "kind": "ss304",
        "thickness": 1.5,
        "price_per_m2": 410.0,
        "finish": "polished",
        "fire_rating": "A1",
        "antibacterial_rate": 99.9,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "stone12": {
        "name": "人造石 12 mm",
        "kind": "solid_surface",
        "thickness": 12.0,
        "price_per_m2": 520.0,
        "finish": "matte",
        "fire_rating": "A2",
        "antibacterial_rate": 99.2,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "stone20": {
        "name": "人造石 20 mm",
        "kind": "solid_surface",
        "thickness": 20.0,
        "price_per_m2": 780.0,
        "finish": "matte",
        "fire_rating": "A2",
        "antibacterial_rate": 99.2,
        "disinfectants": ["alcohol", "chlorine"],
    },
    "alu40": {
        "name": "铝合金型材 40×40",
        "kind": "aluminum",
        "price_per_m": 46.0,
        "mass_per_m": 1.65,
        "finish": "anodized",
        "fire_rating": "A2",
    },
}

# 品类 → 外形窗口、可用材料与数量窗口。frame 是带铝型材的概率。
SPECS: dict[str, dict[str, Any]] = {
    "nurse_station": dict(
        w=(1800, 2400),
        d=(650, 800),
        bodies=("ab18", "ab25"),
        tops=("stone12", "stone20"),
        frame=0.5,
        counter_h=(1050, 1100),
        worktop_h=(720, 760),
        backsplash=(80, 120),
        qty=(1, 2),
    ),
    "treatment_cabinet": dict(
        w=(700, 1000),
        d=(450, 600),
        h=(1500, 1800),
        bodies=("ab18", "ab25", "ss304-1.2"),
        tops=("stone12", "stone20", "ss304-1.2"),
        frame=0.3,
        doors=(1, 2),
        drawers=(1, 3),
        shelves=(1, 3),
        qty=(1, 4),
    ),
    "medicine_cabinet": dict(
        w=(800, 1200),
        d=(400, 500),
        h=(1600, 1800),
        bodies=("ab18", "ab25", "ss304-1.2"),
        tops=(),
        frame=0.3,
        doors=(2, 2),
        drawers=(0, 0),
        shelves=(3, 5),
        qty=(1, 4),
    ),
    "medical_record_cabinet": dict(
        w=(700, 1000),
        d=(400, 500),
        h=(1100, 1500),
        bodies=("ab18", "ab25"),
        tops=(),
        frame=0.0,
        doors=(0, 0),
        drawers=(3, 6),
        shelves=(0, 0),
        qty=(1, 4),
    ),
    "bedside_cabinet": dict(
        w=(450, 600),
        d=(400, 500),
        h=(650, 850),
        bodies=("ab18", "ab25"),
        tops=("stone12", "stone20"),
        frame=0.0,
        doors=(1, 1),
        drawers=(1, 1),
        shelves=(0, 1),
        qty=(1, 6),
    ),
    "scrub_sink_cabinet": dict(
        w=(800, 1200),
        d=(550, 650),
        bodies=("ab18", "ss304-1.2"),
        tops=("ss304-1.2", "stone12"),
        basins=("ss304-1.0",),
        frame=0.0,
        doors=(1, 2),
        drawers=(0, 0),
        shelves=(0, 1),
        worktop_h=(800, 900),
        backsplash=(80, 120),
        qty=(1, 3),
    ),
    "lab_bench": dict(
        w=(1200, 2400),
        d=(600, 750),
        bodies=("ab18", "ab25", "ss304-1.2"),
        tops=("stone12", "stone20", "ss304-1.2"),
        frame=0.3,
        doors=(0, 0),
        drawers=(0, 0),
        shelves=(1, 2),
        worktop_h=(720, 780),
        backsplash=(80, 120),
        qty=(1, 3),
    ),
    "soiled_utility_cabinet": dict(
        w=(600, 900),
        d=(450, 550),
        h=(900, 1500),
        bodies=("ss304-1.2", "ss304-1.5", "ab18"),
        tops=(),
        frame=0.0,
        doors=(1, 2),
        drawers=(0, 0),
        shelves=(1, 2),
        qty=(1, 4),
    ),
    "linen_cabinet": dict(
        w=(900, 1200),
        d=(450, 550),
        h=(1800, 2000),
        bodies=("ab18", "ab25"),
        tops=(),
        frame=0.0,
        doors=(2, 2),
        drawers=(0, 0),
        shelves=(3, 4),
        qty=(1, 4),
    ),
    "waiting_bench": dict(
        w=(1200, 2400),
        d=(420, 500),
        bodies=("ab18", "ab25"),
        tops=(),
        frame=1.0,
        seats=(2, 4),
        seat_h=(420, 460),
        back_h=(300, 400),
        qty=(1, 4),
    ),
}

_RADIUS_CANDIDATES = (3.0, 3.5, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 25.0)
_CONTACT_CATEGORIES = ("nurse_station", "waiting_bench")
_SHEET_METAL_FACTOR = 3.0

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "medicalfurniture-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = MedicalFurnitureProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _step(rng: random.Random, low: float, high: float, step: int = 10) -> float:
    return float(rng.randrange(int(low) // step, int(high) // step + 1) * step)


def _material(material_id: str) -> dict[str, Any]:
    spec = MATERIALS[material_id]
    raw: dict[str, Any] = {"id": material_id, "name": spec["name"], "kind": spec["kind"], "finish": spec["finish"]}
    if spec["kind"] == "aluminum":
        raw["price_per_m"] = spec["price_per_m"]
        raw["mass_per_m"] = spec["mass_per_m"]
    else:
        raw["thickness"] = spec["thickness"]
        raw["sheet"] = dict(_SHEET)
        raw["price_per_m2"] = spec["price_per_m2"]
        raw["density_kg_m3"] = DENSITY[spec["kind"]]
    raw["fire_rating"] = spec["fire_rating"]
    if "antibacterial_rate" in spec:
        raw["antibacterial_rate"] = spec["antibacterial_rate"]
        raw["disinfectants"] = list(spec["disinfectants"])
    return raw


def _corner_radius(rng: random.Random, key: str, panel: Mapping[str, Any]) -> float:
    thickness = float(panel["thickness"])
    low = 5.0 if key in _CONTACT_CATEGORIES else 3.0
    high = thickness * (_SHEET_METAL_FACTOR if panel["kind"] == "ss304" else 1.0)
    options = [value for value in _RADIUS_CANDIDATES if low - 1e-9 <= value <= high + 1e-9]
    if not options:  # pragma: no cover - 目录里的面板都能给出合法圆角
        return low
    return float(rng.choice(options))


def _sink(rng: random.Random, width: float, depth: float) -> dict[str, Any] | None:
    edge_margin = _step(rng, 100, 140)
    faucet = float(rng.choice((28.0, 35.0, 40.0)))
    max_depth = depth - edge_margin - FAUCET_GAP - faucet - 60.0
    if max_depth < 240.0:
        return None
    cutout_depth = min(_step(rng, 260, 380), float(int(max_depth // 10) * 10))
    cutout_width = min(_step(rng, 350, 600), width - 160.0)
    area_limit = 0.33 * width * depth
    if cutout_width * cutout_depth > area_limit:
        cutout_width = float(int(area_limit / cutout_depth // 10) * 10)
    if cutout_width < 240.0:
        return None
    return {
        "cutout_width_mm": cutout_width,
        "cutout_depth_mm": cutout_depth,
        "bowl_depth_mm": _step(rng, 150, 220),
        "edge_margin_mm": edge_margin,
        "faucet_hole_diameter_mm": faucet,
    }


def _utility_holes(rng: random.Random, key: str, width: float) -> dict[str, Any] | None:
    if key in ("nurse_station", "lab_bench"):
        count = max(1, min(2, int(width // 1000)))
    elif key == "treatment_cabinet":
        count = int(rng.choice((0, 1, 1)))
    else:
        return None
    if count <= 0:
        return None
    return {
        "count": count,
        "diameter_mm": float(rng.choice((35.0, 40.0, 50.0, 60.0))),
        "edge_margin_mm": _step(rng, 70, 110),
        "spacing_mm": _step(rng, 200, 500),
    }


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any]) -> dict[str, Any] | None:
    width = _step(rng, *spec["w"])
    depth = _step(rng, *spec["d"])
    body_id = str(rng.choice(spec["bodies"]))
    top_id = str(rng.choice(spec["tops"])) if spec.get("tops") else None
    basin_id = str(rng.choice(spec["basins"])) if spec.get("basins") else None
    frame_id = "alu40" if rng.random() < float(spec.get("frame", 0.0)) else None
    if key == "waiting_bench" and frame_id is None:
        frame_id = "alu40"

    plinth = float(rng.choice((100.0, 120.0, 150.0)))
    counter_height = worktop_height = seat_height = backsplash = back_height = 0.0
    if key == "nurse_station":
        counter_height = _step(rng, *spec["counter_h"])
        worktop_height = _step(rng, *spec["worktop_h"])
        backsplash = _step(rng, *spec["backsplash"])
        height = counter_height + backsplash
    elif key in ("lab_bench", "scrub_sink_cabinet"):
        worktop_height = _step(rng, *spec["worktop_h"])
        backsplash = _step(rng, *spec["backsplash"])
        height = worktop_height + backsplash
    elif key == "waiting_bench":
        seat_height = _step(rng, *spec["seat_h"])
        back_height = _step(rng, *spec["back_h"])
        height = seat_height + back_height
    else:
        height = _step(rng, *spec["h"])

    door_count = int(rng.randint(*spec["doors"])) if spec.get("doors") else 0
    drawer_count = int(rng.randint(*spec["drawers"])) if spec.get("drawers") else 0
    shelf_count = int(rng.randint(*spec["shelves"])) if spec.get("shelves") else 0
    seat_count = int(rng.randint(*spec["seats"])) if spec.get("seats") else 0

    panel = MATERIALS[top_id] if top_id else MATERIALS[body_id]
    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "quantity": int(rng.randint(*spec["qty"])),
        "width_mm": width,
        "depth_mm": depth,
        "height_mm": height,
        "body_material": body_id,
        "corner_radius_mm": _corner_radius(rng, key, panel),
        "plinth_height_mm": plinth,
        "door_count": door_count,
        "drawer_count": drawer_count,
        "shelf_count": shelf_count,
        "seat_count": seat_count,
        "door_gap_mm": float(rng.choice((1.5, 2.0, 2.5, 3.0))),
        "drawer_gap_mm": float(rng.choice((1.5, 2.0, 2.5))),
        "hinges_per_door": 2 if door_count > 0 else 0,
        "foot_pedal": key == "soiled_utility_cabinet",
        "sealed": key == "soiled_utility_cabinet",
        "load": {"shelf_load_kg": 0.0, "cabinet_load_kg": 0.0, "worktop_load_kg_m2": 0.0},
    }
    if top_id:
        raw["worktop_material"] = top_id
    if basin_id:
        raw["basin_material"] = basin_id
    if frame_id:
        raw["frame_material"] = frame_id
    if counter_height:
        raw["counter_height_mm"] = counter_height
    if worktop_height:
        raw["worktop_height_mm"] = worktop_height
    if seat_height:
        raw["seat_height_mm"] = seat_height
        raw["back_height_mm"] = back_height
    if backsplash:
        raw["backsplash_height_mm"] = backsplash
    if key == "scrub_sink_cabinet":
        sink = _sink(rng, width, depth)
        if sink is None:
            return None
        raw["sink"] = sink
    holes = _utility_holes(rng, key, width)
    if holes:
        raw["utility_holes"] = holes
    if key == "linen_cabinet":
        raw["vent_holes"] = {"count": 2, "diameter_mm": float(rng.choice((40.0, 50.0)))}
    return raw


def _complete(rng: random.Random, raw: dict[str, Any], item) -> None:
    """按真实几何回填铰链数、承载声明与通风孔数量。"""
    if raw["door_count"] > 0:
        raw["hinges_per_door"] = item.required_hinges + int(rng.choice((0, 0, 1)))
    load = dict(raw["load"])
    if item.shelf_count > 0 and item.shelf_capacity_kg > 0:
        shelf_load = round(item.shelf_capacity_kg * rng.uniform(0.35, 0.9), 1)
        load["shelf_load_kg"] = shelf_load
        load["cabinet_load_kg"] = round(shelf_load * item.shelf_count, 1)
    if item.worktop is not None and item.worktop_capacity_kg_m2 > 0:
        load["worktop_load_kg_m2"] = round(item.worktop_capacity_kg_m2 * rng.uniform(0.3, 0.8), 1)
    raw["load"] = load
    vent = raw.get("vent_holes")
    door = item.door_part
    if vent and door is not None:
        diameter = float(vent["diameter_mm"])
        hole_area = math.pi * (diameter / 2.0) ** 2
        target = rng.uniform(0.02, 0.05)
        max_count = 2 * max(1, int(door.length // (1.5 * diameter)))
        wanted = math.ceil(target * door.unit_area_m2 * 1_000_000.0 / hole_area)
        vent["count"] = int(max(2, min(max_count, wanted)))


def _design(rng: random.Random, label: str, ordinal: int, item: Mapping[str, Any]) -> dict[str, Any]:
    materials: list[dict[str, Any]] = []
    for key in ("body_material", "worktop_material", "basin_material", "frame_material"):
        material_id = item.get(key)
        if material_id and material_id not in {row["id"] for row in materials}:
            materials.append(_material(str(material_id)))
    return {
        "contract": "design.medicalfurniture@1.0.0",
        "vertical": "medicalfurniture",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "sheet_spacing_mm": round(rng.uniform(3.0, 12.0), 1),
            "trim_mm": 10.0,
            "edge_band_thickness_mm": float(rng.choice((0.8, 1.0, 2.0))),
            "cut_speed_m_per_min": 16.0,
            "edge_band_speed_m_per_min": 12.0,
            "cnc_seconds_per_hole": 12.0,
            "bend_speed_m_per_min": 5.0,
            "weld_speed_m_per_min": 0.6,
            "assembly_minutes_per_part": 6.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 90.0,
            "ss304_per_kg": 38.0,
            "edge_band_per_m": 3.5,
            "weld_per_m": 14.0,
            "hinge_price": 12.0,
            "slide_price": 45.0,
            "handle_price": 18.0,
            "pedal_price": 160.0,
            "faucet_price": 320.0,
            "setup_per_item": 30.0,
            "overhead_rate": 0.1,
            "margin_rate": 0.15,
            "tax_rate": 0.13,
        },
        "materials": materials,
        "items": [dict(item)],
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
    rng = random.Random(f"product-forge/medicalfurniture/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        raw = _item(rng, key, label, spec)
        if raw is None:
            continue
        probe = _design(rng, label, ordinal, raw)
        try:
            items = MedicalFurnitureProcessEngine().process(probe)
        except DesignError as exc:
            last_error = str(exc)
            continue
        _complete(rng, raw, items[0])
        design = _design(rng, label, ordinal, raw)
        ok, reason = design_passes(design)
        if ok:
            return (f"medicalfurniture-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    label = dict(CATEGORIES).get(str(items[0].get("category", "")), "医疗家具")
    return {"category": label, "size": f"{width:g}×{height:g}"}
