"""展陈/展台规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import CATEGORY_SPEC, CONNECTIONS, DesignError
from .process import REQUIRED_KINDS, ExhibitionProcessEngine, acrylic_parent_size
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("standard_booth", "标准展位"),
    ("custom_booth", "特装展台"),
    ("display_case", "展柜"),
    ("podium", "展台"),
    ("backdrop", "背景墙"),
    ("reception_desk", "接待台"),
    ("shelving", "层架"),
    ("lightbox", "灯箱"),
    ("platform", "地台"),
    ("meeting_table", "洽谈桌"),
)

# w/h/d：外形尺寸窗口（mm）；graphic：喷绘覆盖率窗口；levels/faces：层数与发光面数。
SPECS: dict[str, dict[str, Any]] = {
    "standard_booth": dict(w=(2000, 3000), h=(2400, 2500), d=(2000, 3000), graphic=(0.35, 0.70), overhang=(0, 200), ballast=True),
    "custom_booth": dict(w=(4000, 6000), h=(2500, 3500), d=(3000, 4000), graphic=(0.30, 0.65), overhang=(0, 200), ballast=True),
    "display_case": dict(w=(800, 1600), h=(1200, 2000), d=(400, 800), ballast=True),
    "podium": dict(w=(500, 1000), h=(900, 1200), d=(400, 700)),
    "backdrop": dict(w=(2000, 5000), h=(2400, 3000), d=(100, 300), graphic=(0.30, 0.60), ballast=True),
    "reception_desk": dict(w=(1200, 2400), h=(900, 1100), d=(500, 800), graphic=(0.20, 0.50), ballast=True),
    "shelving": dict(w=(800, 1800), h=(1500, 2200), d=(300, 500), levels=(3, 5), ballast=True),
    "lightbox": dict(w=(1200, 2400), h=(800, 1800), d=(100, 250), graphic=(0.40, 0.75), faces=(1, 2), ballast=True),
    "platform": dict(w=(1200, 4000), h=(200, 400), d=(1200, 4000)),
    "meeting_table": dict(w=(1200, 2000), h=(720, 780), d=(700, 1000)),
}

BALLAST_STRUCTURES = {str(CATEGORY_SPEC[key]["structure"]) for key, _ in CATEGORIES if SPECS[key].get("ballast")}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "exhibition-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = ExhibitionProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _wood(thickness: float) -> dict[str, Any]:
    return {
        "id": f"wood-{thickness:g}",
        "name": f"阻燃木结构板 {thickness:g} mm",
        "kind": "wood_board",
        "unit": "m2",
        "fire_rating": "B1",
        "price_per_unit": 92.0,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "density_kg_m3": 700.0,
    }


def _aluminum(series: str) -> dict[str, Any]:
    weight = 1.35 if series == "40" else 2.15
    return {
        "id": f"alu-{series}",
        "name": f"铝型材 {series}×{series}",
        "kind": "aluminum",
        "unit": "m",
        "fire_rating": "A2",
        "price_per_unit": 46.0 if series == "40" else 78.0,
        "unit_weight_kg": weight,
    }


def _acrylic(thickness: float) -> dict[str, Any]:
    return {
        "id": f"acrylic-{thickness:g}",
        "name": f"亚克力板 {thickness:g} mm",
        "kind": "acrylic",
        "unit": "m2",
        "fire_rating": "B1",
        "price_per_unit": 300.0 if thickness >= 8.0 else 190.0,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "density_kg_m3": 1190.0,
    }


def _fabric() -> dict[str, Any]:
    return {
        "id": "fabric-240",
        "name": "阻燃喷绘布 240 g/m²",
        "kind": "fabric",
        "unit": "m2",
        "fire_rating": "B1",
        "price_per_unit": 58.0,
        "unit_weight_kg": 0.32,
    }


def _led() -> dict[str, Any]:
    return {
        "id": "led-2835",
        "name": "LED 模组 2835",
        "kind": "led",
        "unit": "pcs",
        "fire_rating": "none",
        "price_per_unit": 3.2,
        "unit_weight_kg": 0.025,
    }


def _materials(
    structure: str,
    series: str,
    wood_thickness: float,
    acrylic_thickness: float,
    graphic_ratio: float,
) -> list[dict[str, Any]]:
    kinds = list(REQUIRED_KINDS[structure])
    if graphic_ratio > 0 and "fabric" not in kinds:
        kinds.append("fabric")
    builders = {
        "wood_board": lambda: _wood(wood_thickness),
        "aluminum": lambda: _aluminum(series),
        "acrylic": lambda: _acrylic(acrylic_thickness),
        "fabric": _fabric,
        "led": _led,
    }
    return [builders[kind]() for kind in kinds]


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    structure = str(CATEGORY_SPEC[key]["structure"])
    width = float(rng.randrange(spec["w"][0] // 100, spec["w"][1] // 100 + 1) * 100)
    height = float(rng.randrange(spec["h"][0] // 100, spec["h"][1] // 100 + 1) * 100)
    depth = float(rng.randrange(spec["d"][0] // 100, spec["d"][1] // 100 + 1) * 100)
    levels = rng.randint(*spec.get("levels", (1, 1)))
    faces = rng.randint(*spec.get("faces", (1, 1)))
    series = "80" if structure == "platform" else str(rng.choice(("40", "80")))
    connection = str(rng.choice(CONNECTIONS))
    reuse = rng.randint(24, 48) if connection == "cam_lock" else rng.randint(6, 14)
    module_max = float(rng.choice((1000, 1100, 1200)))
    graphic = round(rng.uniform(*spec["graphic"]), 2) if spec.get("graphic") else 0.0
    pitch = float(rng.choice((100, 120, 150))) if structure == "lightbox" else 0.0
    vent_slots = rng.randint(6, 12) if structure == "lightbox" else 0
    overhang = float(rng.choice(spec.get("overhang", (0, 0))))
    load = float(rng.choice((150, 200, 250, 300))) if structure == "platform" else 0.0
    spacing = float(rng.choice((300, 400, 500))) if structure == "platform" else 0.0
    span = round(min(1500.0, depth), 1) if structure == "platform" else 0.0
    return {
        "id": "E1",
        "name": label,
        "category": key,
        "quantity": rng.randint(1, 3),
        "width_mm": width,
        "height_mm": height,
        "depth_mm": depth,
        "frame_series": series,
        "levels": levels,
        "connection": connection,
        "reuse_cycles": reuse,
        "ballast_kg": 0.0,
        "overhang_mm": overhang,
        "module_max_mm": module_max,
        "graphic_ratio": graphic,
        "led_pitch_mm": pitch,
        "faces": faces,
        "vent_slots": vent_slots,
        "load_kg_m2": load,
        "beam_spacing_mm": spacing,
        "beam_span_mm": span,
    }


def _acrylic_thickness(key: str, item: Mapping[str, Any]) -> float:
    parent = acrylic_parent_size(
        key,
        float(item["width_mm"]),
        float(item["height_mm"]),
        float(item["depth_mm"]),
        int(item["levels"]),
        int(item["faces"]),
    )
    area = parent[0] * parent[1] / 1_000_000.0 if parent else 0.0
    return 8.0 if area >= 1.2 else 5.0


def _envelope(
    label: str,
    ordinal: int,
    venue: Mapping[str, float],
    process: Mapping[str, float],
    pricing: Mapping[str, float],
    materials: list[dict[str, Any]],
    item: dict[str, Any],
) -> dict[str, Any]:
    return {
        "contract": "design.exhibition@1.0.0",
        "vertical": "exhibition",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "venue": dict(venue),
        "process": dict(process),
        "pricing": dict(pricing),
        "materials": materials,
        "items": [item],
    }


def _design(rng: random.Random, key: str, label: str, ordinal: int) -> dict[str, Any]:
    spec = SPECS[key]
    item = _item(rng, key, label, spec)
    venue = {
        "aisle_width_mm": float(rng.randrange(20, 31) * 100),
        "booth_grid_mm": 3000.0,
        "ceiling_height_mm": 4500.0,
    }
    process = {
        "sheet_spacing_mm": round(rng.uniform(4.0, 12.0), 1),
        "trim_mm": 10.0,
        "cut_speed_m_per_min": 6.0,
        "cnc_minutes_per_hole": 0.6,
        "assembly_minutes_per_m2": 18.0,
        "print_m2_per_hour": 12.0,
        "light_minutes_per_led": 0.4,
    }
    pricing = {
        "currency": "CNY",
        "labor_rate_per_hour": 120.0,
        "connector_per_piece": 4.5,
        "setup_per_item": 60.0,
        "overhead_rate": 0.12,
        "margin_rate": 0.18,
        "tax_rate": 0.13,
    }
    series = str(item["frame_series"])
    wood_thickness = float(rng.choice((15, 18)))
    acrylic_thickness = _acrylic_thickness(key, item)
    structure = str(CATEGORY_SPEC[key]["structure"])
    materials = _materials(structure, series, wood_thickness, acrylic_thickness, float(item["graphic_ratio"]))
    design = _envelope(label, ordinal, venue, process, pricing, materials, item)
    if structure in BALLAST_STRUCTURES:
        items = ExhibitionProcessEngine().process(design)
        item["ballast_kg"] = round(items[0].self_weight_kg * 0.2, 1)
        design = _envelope(label, ordinal, venue, process, pricing, materials, item)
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
    rng = random.Random(f"product-forge/exhibition/{seed}/{key}/{ordinal}")
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        design = _design(rng, key, label, ordinal)
        ok, reason = design_passes(design)
        if ok:
            return (f"exhibition-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str = "") -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    label = dict(CATEGORIES).get(str(items[0].get("category", "")), "展陈单件")
    return {"category": label, "size": f"{width:g}×{height:g}"}
