"""实验室家具规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import DENSITY, DesignError, worktop_capacity
from .process import LabFurnitureProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("lab_bench", "实验台"),
    ("fume_hood", "通风柜"),
    ("chemical_cabinet", "药品柜"),
    ("glassware_cabinet", "器皿柜"),
    ("balance_table", "天平台"),
    ("sink_table", "洗涤台"),
    ("center_bench", "中央台"),
    ("side_bench", "边台"),
    ("reagent_shelf", "试剂架"),
    ("exhaust_hood", "排风罩"),
)

TOP_THICKNESS = {
    "epoxy": (16.0, 19.0, 25.0, 40.0),
    "phenolic": (12.7, 13.0, 20.0),
    "ceramic": (20.0, 25.0, 30.0),
    "ss304": (1.2, 1.5, 2.0),
    "ss316": (1.2, 1.5, 2.0),
    "pp": (12.0, 15.0, 20.0),
}
BODY_THICKNESS = (18.0,)
PRICE_BY_KIND = {
    "epoxy": 520.0,
    "phenolic": 380.0,
    "ceramic": 680.0,
    "ss304": 720.0,
    "ss316": 880.0,
    "pp": 260.0,
    "moisture_board": 180.0,
    "pp_board": 320.0,
}
LABEL_BY_KIND = {
    "epoxy": "环氧树脂台面",
    "phenolic": "理化板",
    "ceramic": "陶瓷台面",
    "ss304": "304 不锈钢",
    "ss316": "316 不锈钢",
    "pp": "PP 板",
    "moisture_board": "18 mm 防潮板",
    "pp_board": "PP 柜体板",
}

TOP_ALLOWED = {
    "acid": ("epoxy", "pp", "ceramic"),
    "alkali": ("epoxy", "pp", "ceramic"),
    "solvent": ("phenolic", "ceramic", "ss316"),
    "heat": ("ceramic", "ss304", "ss316", "epoxy"),
    "none": ("epoxy", "phenolic", "ceramic", "ss304", "ss316", "pp"),
}
BODY_ALLOWED = {
    "acid": ("pp_board",),
    "alkali": ("pp_board",),
    "solvent": ("moisture_board", "pp_board"),
    "heat": ("moisture_board", "pp_board"),
    "none": ("moisture_board", "pp_board"),
}

# w/h/d：外形；tops：可用台面；mediums：介质；qty：数量；utilities：水电孔数量；plan 为额外结构参数
SPECS: dict[str, dict[str, Any]] = {
    "lab_bench": dict(
        w=(900, 1800), h=(750, 900), d=(600, 750), tops=("epoxy", "phenolic", "ceramic"),
        mediums=("acid", "alkali", "solvent", "heat", "none"), qty=(1, 4), utilities=(1, 3),
    ),
    "fume_hood": dict(
        w=(1200, 1800), h=(2000, 2400), d=(700, 900), tops=("ceramic", "epoxy", "pp"),
        mediums=("acid", "alkali", "none"), qty=(1, 2), utilities=(1, 2), airflow="hood",
    ),
    "chemical_cabinet": dict(
        w=(600, 1200), h=(1600, 2000), d=(400, 600), tops=(),
        mediums=("acid", "alkali"), qty=(1, 4), utilities=(0, 0),
    ),
    "glassware_cabinet": dict(
        w=(600, 1200), h=(1600, 2000), d=(400, 600), tops=(),
        mediums=("none", "solvent"), qty=(1, 3), utilities=(0, 0),
    ),
    "balance_table": dict(
        w=(800, 1200), h=(750, 850), d=(600, 700), tops=("epoxy", "ceramic"),
        mediums=("none",), qty=(1, 2), utilities=(0, 0), balance=True,
    ),
    "sink_table": dict(
        w=(1200, 1800), h=(750, 900), d=(600, 750), tops=("epoxy", "ceramic", "ss304"),
        mediums=("acid", "alkali", "none"), qty=(1, 2), utilities=(1, 2), sink=True,
    ),
    "center_bench": dict(
        w=(1200, 2400), h=(750, 900), d=(1000, 1200), tops=("epoxy", "phenolic", "ceramic"),
        mediums=("acid", "alkali", "solvent", "none"), qty=(1, 2), utilities=(1, 3),
    ),
    "side_bench": dict(
        w=(900, 2000), h=(750, 900), d=(450, 600), tops=("epoxy", "phenolic", "ceramic", "pp"),
        mediums=("acid", "alkali", "solvent", "heat", "none"), qty=(1, 4), utilities=(1, 2),
    ),
    "reagent_shelf": dict(
        w=(800, 1500), h=(800, 1200), d=(250, 350), tops=(),
        mediums=("acid", "alkali", "solvent", "none"), qty=(1, 3), utilities=(0, 0),
    ),
    "exhaust_hood": dict(
        w=(800, 1500), h=(800, 1200), d=(800, 1200), tops=(),
        mediums=("acid", "alkali", "solvent"), qty=(1, 2), utilities=(0, 0), airflow="exhaust",
    ),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "labfurniture-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = LabFurnitureProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _price(kind: str, thickness: float) -> float:
    base = PRICE_BY_KIND[kind]
    if kind in ("ss304", "ss316"):
        return round(base, 1)
    if kind in ("moisture_board", "pp_board"):
        return round(base * (thickness / 18.0), 1)
    return round(base * (thickness / 19.0), 1)


def _material(kind: str, thickness: float) -> dict[str, Any]:
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{LABEL_BY_KIND[kind]} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": _price(kind, thickness),
        "density_kg_m3": DENSITY[kind],
    }


def _utilities(rng: random.Random, count: int, width: float, depth: float, sink: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    kinds = ("water", "gas", "electric", "drain")
    for index in range(count):
        placed = False
        for _ in range(60):
            diameter = float(rng.choice([30.0, 35.0, 40.0, 50.0]))
            if sink is not None:
                x = rng.uniform(120.0, 220.0)
                y = rng.uniform(150.0, depth - 150.0)
            else:
                x = rng.uniform(120.0, width - 120.0)
                y = rng.uniform(120.0, depth - 120.0)
            if any(((x - row["x_mm"]) ** 2 + (y - row["y_mm"]) ** 2) ** 0.5 < 150.0 for row in rows):
                continue
            rows.append({"kind": kinds[index % len(kinds)], "x_mm": round(x, 1), "y_mm": round(y, 1), "diameter_mm": diameter})
            placed = True
            break
        if not placed:
            raise DesignError("水电孔排布失败")
    return rows


def _airflow(rng: random.Random, width: float, height: float, mode: str) -> tuple[dict[str, Any], dict[str, Any]]:
    opening_width = (width - 120.0) if mode == "hood" else width
    opening_height = float(rng.choice([400.0, 450.0, 500.0, 550.0, 600.0])) if mode == "hood" else height
    target = rng.uniform(0.45, 0.55)
    opening_area = opening_width * opening_height / 1_000_000.0
    airflow = target * opening_area * 3600.0
    duct_diameter = (4.0 * (airflow / 3600.0 / 10.0) / math.pi) ** 0.5 * 1000.0
    payload = {
        "airflow_m3h": round(airflow, 1),
        "opening_width_mm": round(opening_width, 1),
        "opening_height_mm": round(opening_height, 1),
        "duct_diameter_mm": round(duct_diameter, 1),
        "fan_count": int(rng.choice([1, 1, 2])),
        "duct_length_m": round(rng.uniform(3.0, 8.0), 1),
    }
    sash = {
        "width_mm": round(opening_width, 1),
        "height_mm": round(opening_height + 300.0, 1),
        "thickness_mm": 6.0,
    }
    return payload, sash


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], worktop: Mapping[str, Any] | None, body: Mapping[str, Any]) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    depth = float(rng.randrange(spec["d"][0] // 10, spec["d"][1] // 10 + 1) * 10)
    medium = str(rng.choice(spec["mediums"]))
    edge_band = float(rng.choice([1.0, 1.0, 2.0]))

    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "body": body["id"],
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "height_mm": height,
        "depth_mm": depth,
        "medium": medium,
        "load_kg_m2": 0.0,
        "edge_band_mm": edge_band,
        "edge_overhang_mm": 0.0,
        "shelf_layers": 0,
        "shelf_load_kg": 0.0,
        "leveling_feet": 0,
        "vibration_pad": False,
    }
    if worktop is not None:
        capacity = worktop_capacity(worktop["kind"], float(worktop["thickness"]))
        low, high = (0.5, 0.8) if spec.get("balance") else (0.35, 0.8)
        raw["worktop"] = worktop["id"]
        raw["load_kg_m2"] = float(max(10.0, round(rng.uniform(low, high) * capacity / 5.0) * 5.0))
        raw["edge_overhang_mm"] = float(rng.choice([15.0, 20.0, 25.0, 30.0]))

    sink_payload = None
    if spec.get("sink"):
        sink_width = min(float(rng.randrange(40, 56) * 10), width - 200.0)
        sink_height = min(float(rng.randrange(35, 46) * 10), depth - 200.0)
        # 水槽面积占比控制在 35% 以内
        while sink_width * sink_height > 0.35 * width * depth:
            sink_width -= 20.0
            sink_height -= 10.0
        sink_payload = {"width_mm": sink_width, "height_mm": sink_height, "depth_mm": float(rng.choice([180.0, 200.0, 220.0]))}
        raw["sink"] = sink_payload

    if spec.get("airflow"):
        airflow, sash = _airflow(rng, width, height, str(spec["airflow"]))
        raw["airflow"] = airflow
        if spec["airflow"] == "hood":
            raw["sash"] = sash

    if sys_utilities := spec.get("utilities"):
        count = rng.randint(*sys_utilities)
        if count:
            raw["utilities"] = _utilities(rng, count, width, depth, sink_payload)

    if key == "reagent_shelf":
        raw["shelf_layers"] = rng.randint(2, 4)
        raw["shelf_load_kg"] = float(rng.randrange(20, 41, 5))
    if spec.get("balance"):
        raw["leveling_feet"] = 4
        raw["vibration_pad"] = True
    return raw


def _design(rng: random.Random, label: str, ordinal: int, materials: list[dict[str, Any]], item: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract": "design.labfurniture@1.0.0",
        "vertical": "labfurniture",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "saw_kerf_mm": 3.2,
            "spacing_mm": round(rng.uniform(4.0, 12.0), 1),
            "trim_mm": 10.0,
            "cut_speed_m_per_min": 12.0,
            "edge_m_per_min": 6.0,
            "cnc_minutes_per_hole": 0.5,
            "weld_speed_m_per_min": 0.6,
            "assembly_minutes_per_item": 20.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 105.0,
            "edge_band_per_m": 4.5,
            "hinge_price": 8.0,
            "handle_price": 12.0,
            "fan_price": 850.0,
            "duct_per_m": 95.0,
            "setup_per_item": 30.0,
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
    rng = random.Random(f"product-forge/labfurniture/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        medium = str(rng.choice(spec["mediums"]))
        tops = [kind for kind in spec["tops"] if kind in TOP_ALLOWED[medium]]
        worktop = None
        materials: list[dict[str, Any]] = []
        if top_kind := (str(rng.choice(tops)) if tops else ""):
            thicknesses = list(TOP_THICKNESS[top_kind])
            if spec.get("balance"):
                thicknesses = [value for value in thicknesses if value >= 25.0]
            thickness = float(rng.choice(thicknesses))
            worktop = _material(top_kind, thickness)
            materials.append(worktop)
        body_kind = str(rng.choice(BODY_ALLOWED[medium]))
        body = _material(body_kind, float(rng.choice(BODY_THICKNESS)))
        materials.append(body)
        item = _item(rng, key, label, spec, worktop, body)
        item["medium"] = medium
        design = _design(rng, label, ordinal, materials, item)
        ok, reason = design_passes(design)
        if ok:
            return (f"labfurniture-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    depth = max(float(item["depth_mm"]) for item in items)
    label = dict(CATEGORIES).get(str(items[0].get("category", "")), "实验室家具")
    return {"category": label, "size": f"{width:g}×{height:g}×{depth:g}"}
