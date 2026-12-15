"""电气成套/配电柜规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import BUSBAR_SECTIONS, COMPONENT_SPEC, DENSITY, DesignError, required_supports
from .process import SwitchgearProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("power_cabinet", "动力配电柜"),
    ("lighting_box", "照明配电箱"),
    ("control_cabinet", "控制柜"),
    ("vfd_cabinet", "变频柜"),
    ("softstarter_cabinet", "软启动柜"),
    ("ats_cabinet", "双电源柜"),
    ("capacitor_cabinet", "电容补偿柜"),
    ("metering_cabinet", "计量柜"),
    ("console", "操作台"),
    ("busway", "母线槽"),
)

THICKNESS = {"spcc": (1.5, 2.0, 2.5), "aluzinc": (1.5, 2.0), "ss304": (1.5, 2.0)}
PRICE_BY_KIND = {"spcc": 52.0, "aluzinc": 68.0, "ss304": 215.0}
LABEL_BY_KIND = {"spcc": "冷轧钢板 SPCC", "aluzinc": "敷铝锌板", "ss304": "304 不锈钢"}
FINISH_BY_KIND = {"spcc": ("powder", "galvanized"), "aluzinc": ("galvanized",), "ss304": ("none",)}

# w/h/d：柜体外形（母线槽的 d 是沿母线方向的长度）；ips：允许的防护等级；plan：元件清单
SPECS: dict[str, dict[str, Any]] = {
    "power_cabinet": dict(
        w=(600, 800), h=(1800, 2200), d=(400, 600), current=(250, 630), voltage=(400.0,),
        ips=("IP30", "IP31", "IP54"), qty=(1, 3),
        plan=[("breaker", (1, 2)), ("meter", (1, 1)), ("terminal", (1, 2)), ("lock", (1, 1)), ("fan", (0, 1))],
    ),
    "lighting_box": dict(
        w=(600, 900), h=(800, 1200), d=(200, 250), current=(63, 160), voltage=(400.0,),
        ips=("IP30", "IP41", "IP54"), qty=(1, 4),
        plan=[("breaker", (2, 2)), ("terminal", (1, 1)), ("lock", (1, 1))],
    ),
    "control_cabinet": dict(
        w=(600, 800), h=(1600, 2000), d=(400, 600), current=(63, 160), voltage=(400.0,),
        ips=("IP54", "IP55"), qty=(1, 3),
        plan=[("breaker", (1, 1)), ("contactor", (2, 3)), ("meter", (1, 1)), ("terminal", (1, 1)), ("lock", (1, 1))],
    ),
    "vfd_cabinet": dict(
        w=(800, 1000), h=(2000, 2200), d=(500, 600), current=(160, 400), voltage=(400.0,),
        ips=("IP21", "IP54"), qty=(1, 2),
        plan=[("breaker", (1, 1)), ("vfd", (1, 1)), ("meter", (1, 1)), ("fan", (2, 2)), ("terminal", (1, 1))],
    ),
    "softstarter_cabinet": dict(
        w=(600, 800), h=(1800, 2000), d=(450, 600), current=(160, 400), voltage=(400.0,),
        ips=("IP21", "IP54"), qty=(1, 2),
        plan=[("breaker", (1, 1)), ("softstarter", (1, 1)), ("meter", (1, 1)), ("fan", (2, 2)), ("terminal", (1, 1))],
    ),
    "ats_cabinet": dict(
        w=(600, 800), h=(1600, 1800), d=(400, 500), current=(250, 630), voltage=(400.0,),
        ips=("IP30", "IP54"), qty=(1, 2),
        plan=[("ats", (1, 1)), ("breaker", (2, 2)), ("meter", (1, 1)), ("lock", (1, 1))],
    ),
    "capacitor_cabinet": dict(
        w=(800, 1000), h=(2000, 2200), d=(600, 800), current=(250, 400), voltage=(400.0,),
        ips=("IP21", "IP31"), qty=(1, 2),
        plan=[("breaker", (1, 1)), ("capacitor", (3, 4)), ("meter", (1, 1)), ("fan", (1, 2))],
    ),
    "metering_cabinet": dict(
        w=(600, 800), h=(1600, 1800), d=(300, 400), current=(100, 250), voltage=(400.0,),
        ips=("IP30", "IP41"), qty=(1, 3),
        plan=[("meter", (2, 2)), ("breaker", (1, 1)), ("terminal", (1, 1)), ("lock", (1, 1))],
    ),
    "console": dict(
        w=(1000, 1600), h=(750, 900), d=(700, 900), current=(63, 100), voltage=(400.0,),
        ips=("IP30", "IP54"), qty=(1, 2),
        plan=[("meter", (1, 1)), ("terminal", (1, 1))],
    ),
    "busway": dict(
        w=(100, 200), h=(80, 150), d=(1000, 2400), current=(400, 1250), voltage=(400.0,),
        ips=("IP54", "IP65"), qty=(1, 4), plan=[],
    ),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "switchgear-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = SwitchgearProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(rng: random.Random, kind: str, thickness: float, finish: str) -> dict[str, Any]:
    base = PRICE_BY_KIND[kind]
    return {
        "id": f"{kind}-{thickness:g}-{finish}",
        "name": f"{LABEL_BY_KIND[kind]} {thickness:g} mm（{finish}）",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "price_per_m2": round(base * (0.8 + 0.4 * thickness), 1),
        "density_kg_m3": DENSITY[kind],
        "finish": finish,
    }


def _components(rng: random.Random, plan: list[tuple[str, tuple[int, int]]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, (kind, (low, high)) in enumerate(plan):
        quantity = rng.randint(low, high)
        if quantity <= 0:
            continue
        rows.append({"id": f"C{index + 1}", "name": COMPONENT_SPEC[kind]["label"], "kind": kind, "quantity": quantity})
    return rows


def _busbar(current: float, length: float, phases: int) -> dict[str, Any]:
    need = current / 2.2
    width, thickness = BUSBAR_SECTIONS[-1]
    for candidate_w, candidate_t in BUSBAR_SECTIONS:
        if candidate_w * candidate_t >= need:
            width, thickness = candidate_w, candidate_t
            break
    return {
        "width_mm": width,
        "thickness_mm": thickness,
        "length_mm": round(length, 1),
        "phases": phases,
        "current_a": current,
    }


def _door_gap(rng: random.Random, ip: str) -> float:
    digit = ip[2]
    if digit == "2":
        return round(rng.uniform(6.0, 10.0), 1)
    if digit == "3":
        return round(rng.uniform(3.0, 5.5), 1)
    if digit == "4":
        return round(rng.uniform(2.0, 3.8), 1)
    return round(rng.uniform(1.0, 1.9), 1)


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], material: Mapping[str, Any]) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    depth = float(rng.randrange(spec["d"][0] // 10, spec["d"][1] // 10 + 1) * 10)
    current = float(rng.randrange(spec["current"][0] // 10, spec["current"][1] // 10 + 1) * 10)
    ip = str(rng.choice(spec["ips"]))
    gasket = ip in ("IP54", "IP55", "IP65") or bool(rng.getrandbits(1))

    if key == "busway":
        length = depth
        phases = 4
        surface_clearance = 10.0
        creepage = 14.0
    elif key == "console":
        length = width - 200.0
        phases = 3
        surface_clearance = 8.0
        creepage = 12.5
    else:
        length = height - 100.0
        phases = 3
        surface_clearance = 8.0
        creepage = 12.5

    busbar = _busbar(current, length, phases)
    area = busbar["width_mm"] * busbar["thickness_mm"]

    raw: dict[str, Any] = {
        "id": "P1",
        "name": label,
        "category": key,
        "material": material["id"],
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "height_mm": height,
        "depth_mm": depth,
        "ip_rating": ip,
        "gasket": gasket,
        "voltage_v": float(rng.choice(spec["voltage"])),
        "components": _components(rng, spec["plan"]),
        "busbar": busbar,
        "cable": {
            "length_m": round(rng.uniform(3.0, 12.0), 1),
            "section_mm2": float(rng.choice([2.5, 4.0, 6.0, 10.0, 16.0])),
            "cores": int(rng.choice([3, 4, 5])),
        },
        "clearance_mm": surface_clearance + float(rng.choice([0.0, 1.0, 2.0, 4.0])),
        "creepage_mm": creepage + float(rng.choice([0.0, 1.0, 2.0, 5.0])),
        "pe_busbar_mm2": round(max(16.0, 0.5 * area), 1),
        "busbar_support_count": required_supports(length, 400.0, 2) + int(rng.choice([0, 0, 1])),
    }
    return raw


def _design(rng: random.Random, label: str, ordinal: int, material: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    thickness = float(material["thickness"])
    return {
        "contract": "design.switchgear@1.0.0",
        "vertical": "switchgear",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "laser_kerf_mm": 0.2,
            "sheet_spacing_mm": round(rng.uniform(4.0, 12.0), 1),
            "trim_mm": 10.0,
            "door_gap_mm": _door_gap(rng, str(item["ip_rating"])),
            "bend_radius_mm": round(rng.uniform(1.2, 2.4) * thickness, 1),
            "cut_speed_m_per_min": 18.0,
            "bend_speed_m_per_min": 6.0,
            "weld_speed_m_per_min": 0.8,
            "paint_m2_per_hour": 14.0,
            "assembly_minutes_per_component": 12.0,
            "wiring_minutes_per_component": 18.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 95.0,
            "busbar_per_kg": 78.0,
            "cable_per_m": 18.0,
            "paint_per_m2": 55.0,
            "weld_per_m": 12.0,
            "setup_per_item": 25.0,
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
    rng = random.Random(f"product-forge/switchgear/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        kind = str(rng.choice(("spcc", "aluzinc", "ss304")))
        choices = [value for value in THICKNESS[kind] if value >= 2.0] if _tall(spec) else list(THICKNESS[kind])
        thickness = float(rng.choice(choices))
        finish = str(rng.choice(FINISH_BY_KIND[kind]))
        material = _material(rng, kind, thickness, finish)
        item = _item(rng, key, label, spec, material)
        design = _design(rng, label, ordinal, material, item)
        ok, reason = design_passes(design)
        if ok:
            return (f"switchgear-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def _tall(spec: Mapping[str, Any]) -> bool:
    return spec["h"][1] >= 1800


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    depth = max(float(item["depth_mm"]) for item in items)
    label = dict(CATEGORIES).get(str(items[0].get("category", "")), "成套单件")
    return {"category": label, "size": f"{width:g}×{height:g}×{depth:g}"}
