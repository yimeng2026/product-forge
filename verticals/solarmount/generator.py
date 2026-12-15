"""光伏支架规格生成器：10 个品类均分，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import (
    ALUMINUM_SECTIONS,
    CATEGORY_SPEC,
    KIND_DENSITY,
    KIND_MODULUS,
    KIND_STRENGTH,
    SECTIONS,
    STEEL_SECTIONS,
    DesignError,
    LoadCase,
)
from .process import SolarMountProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("roof_mount", "屋顶支架"),
    ("ground_mount", "地面支架"),
    ("carport", "车棚"),
    ("tracker", "跟踪支架"),
    ("post", "立柱"),
    ("beam", "横梁"),
    ("brace", "斜撑"),
    ("connector", "连接件"),
    ("foundation", "基础"),
    ("inverter_bracket", "逆变器支架"),
)

# 品类几何窗口：跨度/立柱高/排数/每排组件数/横梁间距/倾角。
GEOMETRY: dict[str, dict[str, Any]] = {
    "roof_mount": {"span": (1200, 2400), "height": (300, 800), "rows": (1, 3), "modules": (8, 16), "beam": (1000, 1500), "tilt": (5, 35)},
    "ground_mount": {"span": (2400, 3000), "height": (1500, 2500), "rows": (1, 3), "modules": (10, 20), "beam": (1000, 1500), "tilt": (15, 35)},
    "carport": {"span": (2400, 3000), "height": (2400, 3200), "rows": (1, 2), "modules": (8, 16), "beam": (1000, 1500), "tilt": (5, 15)},
    "tracker": {"span": (2400, 3000), "height": (1500, 2200), "rows": (1, 3), "modules": (10, 20), "beam": (1000, 1400), "tilt": (0, 20)},
    "post": {"span": (1200, 2000), "height": (1500, 3000), "rows": (1, 1), "modules": (8, 12), "beam": (1000, 1400), "tilt": (10, 30)},
    "beam": {"span": (2400, 3000), "height": (600, 1200), "rows": (1, 2), "modules": (8, 14), "beam": (1000, 1500), "tilt": (10, 30)},
    "brace": {"span": (1200, 2600), "height": (1200, 2400), "rows": (1, 1), "modules": (8, 12), "beam": (1000, 1400), "tilt": (10, 30)},
    "connector": {"span": (800, 2000), "height": (300, 600), "rows": (1, 1), "modules": (6, 10), "beam": (1000, 1400), "tilt": (5, 20)},
    "foundation": {"span": (2000, 3000), "height": (800, 1500), "rows": (1, 1), "modules": (8, 12), "beam": (1000, 1400), "tilt": (5, 20)},
    "inverter_bracket": {"span": (800, 1500), "height": (300, 600), "rows": (1, 1), "modules": (6, 10), "beam": (800, 1200), "tilt": (0, 15)},
}

MATERIAL_LABEL = {"Q235": "热轧钢板 Q235", "Q355": "低合金钢板 Q355", "6063": "铝型材 6063-T5"}
MATERIAL_PRICE = {"Q235": 5.4, "Q355": 5.9, "6063": 22.5}
STEEL_THICKNESS = (3.0, 3.5, 4.0, 5.0, 6.0)
ALUMINUM_THICKNESS = (2.0, 2.5, 3.0)

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "solarmount-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = SolarMountProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(kind: str, thickness: float, finish: str) -> dict[str, Any]:
    return {
        "id": f"{kind}-{thickness:g}-{finish}",
        "name": f"{MATERIAL_LABEL[kind]} {thickness:g} mm（{finish}）",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_kg": MATERIAL_PRICE[kind],
        "density_kg_m3": KIND_DENSITY[kind],
        "finish": finish,
    }


def _site(rng: random.Random) -> dict[str, Any]:
    return {
        "basic_wind_pressure_kpa": float(rng.choice((0.30, 0.35, 0.40, 0.45, 0.50))),
        "height_coefficient": float(rng.choice((0.8, 0.9, 1.0, 1.1, 1.2))),
        "snow_load_kpa": float(rng.choice((0.20, 0.25, 0.30, 0.35))),
        "snow_factor": float(rng.choice((0.7, 0.8, 1.0))),
        "exposure": str(rng.choice(("C3", "C4"))),
    }


def _loads(site: Mapping[str, Any]) -> LoadCase:
    return LoadCase(
        basic_wind_kpa=float(site["basic_wind_pressure_kpa"]),
        height_coefficient=float(site["height_coefficient"]),
        snow_kpa=float(site["snow_load_kpa"]),
        snow_factor=float(site["snow_factor"]),
        exposure=str(site["exposure"]),
    )


def _beam_section(
    aluminum: bool,
    span: float,
    beam_spacing: float,
    control_kpa: float,
    strength: float,
    modulus: float,
    denominator: int,
) -> str:
    q = control_kpa * beam_spacing / 1000.0
    moment = q * (span / 1000.0) ** 2 / 8.0
    allowed = span / denominator
    candidates = sorted(ALUMINUM_SECTIONS if aluminum else STEEL_SECTIONS, key=lambda key: SECTIONS[key].modulus_mm3)
    for key in candidates:
        section = SECTIONS[key]
        stress = moment * 1_000_000.0 / section.modulus_mm3
        deflection = 5.0 * q * span**4 / (384.0 * modulus * section.inertia_mm4)
        if stress <= 0.7 * strength and deflection <= 0.7 * allowed:
            return key
    return candidates[-1]


def _post_section(aluminum: bool, axial_kn: float, strength: float) -> str:
    candidates = sorted(ALUMINUM_SECTIONS if aluminum else STEEL_SECTIONS, key=lambda key: SECTIONS[key].area_mm2)
    for key in candidates:
        if axial_kn * 1000.0 / (0.8 * SECTIONS[key].area_mm2) <= 0.5 * strength:
            return key
    return candidates[-1]


def _foundation(rng: random.Random, span: float, height: float, beam_spacing: float, wind_kpa: float) -> dict[str, Any]:
    tributary = (span / 1000.0) * (beam_spacing / 1000.0)
    moment = wind_kpa * tributary * (height / 1000.0)
    assumed_volume = moment / 9.6  # 力臂按 0.4 m、混凝土 24 kN/m³
    depth = float(rng.choice((1000.0, 1100.0, 1200.0)))
    side = max(800.0, math.ceil(math.sqrt(assumed_volume * 1_000_000.0 / (depth / 1000.0)) / 50.0) * 50.0)
    return {
        "length_mm": side,
        "width_mm": side,
        "depth_mm": depth,
        "grade": str(rng.choice(("C25", "C30", "C35"))),
    }


def _candidate(rng: random.Random, key: str, label: str, ordinal: int) -> dict[str, Any]:
    geometry = GEOMETRY[key]
    aluminum = key in ("roof_mount", "inverter_bracket") and rng.random() < 0.25
    if aluminum:
        kind = "6063"
        thickness = float(rng.choice(ALUMINUM_THICKNESS))
        finish = "anodized"
    else:
        kind = str(rng.choice(("Q235", "Q355")))
        thickness = float(rng.choice(STEEL_THICKNESS))
        finish = "hotdip"
    material = _material(kind, thickness, finish)
    site = _site(rng)
    loads = _loads(site)
    control = loads.control_kpa
    strength = KIND_STRENGTH[kind]
    modulus = KIND_MODULUS[kind]

    low, high = geometry["span"]
    if aluminum:
        low, high = 1200, 1600
    span = float(rng.randrange(low // 100, high // 100 + 1) * 100)
    height = float(rng.randrange(geometry["height"][0] // 50, geometry["height"][1] // 50 + 1) * 50)
    rows = int(rng.randint(*geometry["rows"]))
    modules = int(rng.randint(*geometry["modules"]))
    module_length = float(rng.choice((2100.0, 2278.0, 2350.0)))
    module_width = float(rng.choice((1000.0, 1050.0, 1100.0, 1134.0)))
    beam_spacing = float(rng.randrange(geometry["beam"][0] // 50, geometry["beam"][1] // 50 + 1) * 50)
    tilt = float(rng.choice(tuple(range(geometry["tilt"][0], geometry["tilt"][1] + 1, 5))))
    row_spacing = math.ceil(module_length * 1.2 / 50.0) * 50.0 + float(rng.choice((0.0, 100.0, 200.0, 300.0)))

    members = CATEGORY_SPEC[key]["members"]
    sections: dict[str, str] = {}
    beam_key = ""
    if "beam" in members:
        beam_key = _beam_section(
            aluminum, span, beam_spacing, control, strength, modulus, int(CATEGORY_SPEC[key]["deflection"])
        )
        sections["beam"] = beam_key
    if "post" in members:
        q = control * beam_spacing / 1000.0
        axial = (rows + 1) * q * (span / 1000.0) / 2.0 + 0.3
        sections["post"] = _post_section(aluminum, axial, strength)
    if "brace" in members:
        sections["brace"] = "AL60x40x2.0" if aluminum else str(rng.choice(("C80x40x15x2.5", "SHS60x40x2.5")))
    if "tube" in members:
        sections["tube"] = str(rng.choice(("SHS120x60x4.0", "SHS150x100x5.0")))

    bolt_diameter = float(rng.choice((10, 12, 16)))
    connector_holes = int(rng.choice((4, 4, 6)))
    hole_edge = float(int(1.5 * bolt_diameter) + rng.choice((3, 5, 8)))
    hole_pitch = float(int(3.0 * bolt_diameter) + rng.choice((4, 6, 10)))
    zinc_um = float((65 if loads.exposure == "C3" else 85) + rng.choice((5, 10, 15, 20)))

    item: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": int(rng.randint(1, 4)),
        "span_mm": span,
        "height_mm": height,
        "tilt_deg": tilt,
        "module_length_mm": module_length,
        "module_width_mm": module_width,
        "modules_per_row": modules,
        "rows": rows,
        "beam_spacing_mm": beam_spacing,
        "row_spacing_mm": row_spacing,
        "foundation_spacing_mm": span,
        "bolt_diameter_mm": bolt_diameter,
        "connector_holes": connector_holes,
        "hole_edge_mm": hole_edge,
        "hole_pitch_mm": hole_pitch,
        "brace_angle_deg": float(rng.choice((30, 40, 45, 50, 60))),
        "zinc_um": zinc_um,
        "sections": sections,
    }
    if CATEGORY_SPEC[key]["foundation"]:
        item["foundation"] = _foundation(rng, span, height, beam_spacing, loads.wind_kpa)
    return _design(rng, label, ordinal, material, item, site)


def _design(
    rng: random.Random,
    label: str,
    ordinal: int,
    material: dict[str, Any],
    item: dict[str, Any],
    site: dict[str, Any],
) -> dict[str, Any]:
    return {
        "contract": "design.solarmount@1.0.0",
        "vertical": "solarmount",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "site": site,
        "process": {
            "sheet_spacing_mm": round(rng.uniform(4.0, 12.0), 1),
            "trim_mm": 10.0,
            "cut_speed_m_per_min": 18.0,
            "punch_holes_per_min": 30.0,
            "bend_speed_m_per_min": 6.0,
            "weld_speed_m_per_min": 0.8,
            "galvanize_m2_per_hour": 12.0,
            "assembly_minutes_per_unit": 35.0,
            "foundation_minutes_per_m3": 90.0,
        },
        "pricing": {
            "currency": "CNY",
            "steel_per_kg": 5.4,
            "aluminum_per_kg": 22.5,
            "connector_per_set": 6.5,
            "concrete_per_m3": 520.0,
            "galvanize_per_m2": 46.0,
            "weld_per_m": 18.0,
            "labor_rate_per_hour": 95.0,
            "setup_per_item": 60.0,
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
    rng = random.Random(f"product-forge/solarmount/{seed}/{key}/{ordinal}")
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        design = _candidate(rng, key, label, ordinal)
        ok, reason = design_passes(design)
        if ok:
            return (f"solarmount-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    first = items[0]
    label = dict(CATEGORIES).get(str(first.get("category", "")), "光伏支架")
    return {"category": label, "size": f"{float(first['span_mm']):g}×{float(first['height_mm']):g}"}
