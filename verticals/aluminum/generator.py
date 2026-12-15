"""铝型材/门窗规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import (
    CATEGORY_SPEC,
    PROFILE_WEIGHTS,
    SERIES_SPEC,
    DesignError,
    hardware_requirements,
    required_corner_cleats,
    required_drain_holes,
    required_glass_thickness,
    wind_pressure,
)
from .process import AluminumProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 80

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("casement_window", "平开窗"),
    ("sliding_window", "推拉窗"),
    ("tilt_turn", "内开内倒"),
    ("awning_window", "上悬窗"),
    ("louver_window", "百叶窗"),
    ("aluminum_door", "铝合金门"),
    ("sunroom", "阳光房"),
    ("screen_window", "纱窗"),
    ("sill_board", "窗台板"),
    ("curtain_wall", "幕墙窗"),
)

SPECS: dict[str, dict[str, Any]] = {
    "casement_window": dict(w=(700, 1600), h=(700, 1700), series=("60", "70", "80")),
    "sliding_window": dict(w=(900, 2000), h=(900, 1800), series=("70", "80")),
    "tilt_turn": dict(w=(600, 1400), h=(700, 1800), series=("70", "80")),
    "awning_window": dict(w=(600, 1500), h=(500, 1200), series=("60", "70")),
    "louver_window": dict(w=(600, 1400), h=(600, 1500), series=("60", "70")),
    "aluminum_door": dict(w=(800, 1600), h=(2000, 2400), series=("80", "100")),
    "sunroom": dict(w=(1200, 2400), h=(1800, 2600), series=("80", "100")),
    "screen_window": dict(w=(600, 1200), h=(700, 1500), series=("60", "70")),
    "sill_board": dict(w=(800, 2400), h=(200, 400), series=("60", "70")),
    "curtain_wall": dict(w=(1800, 3000), h=(1800, 3000), series=("80", "100")),
}

ALLOY_BY_SERIES = {"60": ("6063-T5", "6063-T6"), "70": ("6063-T5", "6063-T6"), "80": ("6063-T5", "6063-T6"), "100": ("6063-T6",)}
PRICE_BY_ALLOY = {"6063-T5": 22.0, "6063-T6": 25.0}

GLASS_CANDIDATES: dict[str, tuple[tuple[str, float], ...]] = {
    "annealed": (("5+12A+5", 5.0), ("6+12A+6", 6.0)),
    "tempered": (("6+12A+6 钢化", 6.0), ("8+12A+8 钢化", 8.0)),
    "laminated": (("5+0.76PVB+5 夹胶", 5.0), ("6+1.14PVB+6 夹胶", 6.0)),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "aluminum-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = AluminumProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _round_step(rng: random.Random, low: int, high: int, step: int) -> float:
    return float(rng.randrange(low // step, high // step + 1) * step)


def _profile_material(series: str, alloy: str, wall: float) -> dict[str, Any]:
    weight_per_m = PROFILE_WEIGHTS[series][wall]
    return {
        "id": f"{series}-{alloy}-{wall:g}",
        "name": f"6063 铝合金型材 {series} 系列 {wall:g} mm",
        "kind": "profile",
        "series": series,
        "alloy": alloy,
        "wall_thickness_mm": wall,
        "weight_per_m_kg": weight_per_m,
        "inertia_mm4": SERIES_SPEC[series]["inertia_mm4"],
        "price_per_kg": PRICE_BY_ALLOY[alloy],
    }


def _glass_material(build: str, thickness: float, glass_type: str, rng: random.Random, sheet: tuple[float, float]) -> dict[str, Any]:
    label = {"annealed": "普通中空玻璃", "tempered": "钢化中空玻璃", "laminated": "夹胶玻璃"}[glass_type]
    return {
        "id": f"glass-{build.replace(' ', '-').replace('+', '_')}",
        "name": f"{label} {build}",
        "kind": "glass",
        "build": build,
        "glass_type": glass_type,
        "pane_thickness_mm": thickness,
        "lites": 2,
        "air_gap_mm": 0.0 if glass_type == "laminated" else 12.0,
        "sheet": {"length": sheet[0], "width": sheet[1]},
        "density_kg_m3": 2500.0,
        "price_per_m2": round(95.0 + 22.0 * thickness + rng.uniform(-6.0, 6.0), 1),
    }


def _panel_material() -> dict[str, Any]:
    return {
        "id": "panel-18",
        "name": "人造石窗台板 18 mm",
        "kind": "panel",
        "thickness": 18.0,
        "sheet": {"length": 2440.0, "width": 1220.0},
        "density_kg_m3": 1250.0,
        "price_per_m2": 180.0,
    }


def _grid(key: str, width: float, height: float, gap: float, face: float, opening: str) -> tuple[int, int, float, float, float, float]:
    frame_width = width - 2.0 * gap
    frame_height = height - 2.0 * gap
    inner_width = frame_width - 2.0 * face
    inner_height = frame_height - 2.0 * face
    if inner_width <= 0 or inner_height <= 0:
        raise DesignError("洞口尺寸过小")
    max_w, max_h = CATEGORY_SPEC[key]["max_sash"]
    if opening == "sliding":
        column_limit = max(max_w * 2.0 - 40.0, 300.0)
        columns = max(1, math.ceil(inner_width / column_limit - 1e-9))
    elif key == "curtain_wall":
        columns = max(1, math.ceil(inner_width / 1500.0 - 1e-9))
    else:
        columns = max(1, math.ceil(inner_width / max_w - 1e-9))
    if key == "curtain_wall":
        rows = max(1, math.ceil(inner_height / 1200.0 - 1e-9))
    else:
        rows = max(1, math.ceil(inner_height / max_h - 1e-9))
    if columns > 5 or rows > 5:
        raise DesignError("分格数过大")
    return columns, rows, frame_width, frame_height, inner_width / columns, inner_height / rows


def _pane_sizes(opening: str, cell_width: float, cell_height: float, face: float, sash_count: int, columns: int, rows: int) -> tuple[float, float, int, float]:
    sash_face = max(36.0, face * 0.6)
    if opening == "sliding":
        sash_width = cell_width / 2.0 + 20.0
        sash_height = cell_height - 20.0
        width = sash_width - 2.0 * sash_face
        height = sash_height - 2.0 * sash_face
        return width, height, 2 * columns * rows, sash_width
    fixed_width = cell_width - 2.0 * face
    fixed_height = cell_height - 2.0 * face
    opening_width = cell_width - 2.0 * sash_face
    opening_height = cell_height - 2.0 * sash_face
    max_width = max(fixed_width, opening_width if sash_count else 0.0)
    max_height = max(fixed_height, opening_height if sash_count else 0.0)
    return max_width, max_height, columns * rows, cell_width


def _item(
    rng: random.Random,
    key: str,
    label: str,
    profile: Mapping[str, Any],
    glass: Mapping[str, Any] | None,
    panel: Mapping[str, Any] | None,
    width: float,
    height: float,
    columns: int,
    rows: int,
    sash_count: int,
    cell_width: float,
    cell_height: float,
    sill_height: float,
) -> dict[str, Any]:
    category = CATEGORY_SPEC[key]
    opening = str(category["opening"])
    if key == "sill_board":
        pane_count = 0
        sash_height = 0.0
        drain_per_unit = 2
    elif opening == "sliding":
        pane_count = 2 * columns * rows
        sash_width = cell_width / 2.0 + 20.0
        sash_height = cell_height - 20.0
        drain_per_unit = required_drain_holes(sash_width)
    else:
        pane_count = columns * rows
        sash_height = cell_height
        drain_per_unit = required_drain_holes(cell_width)
    clamp = lambda value, low, high: max(low, min(high, value))
    water = clamp(int(category["min_water"]) + rng.choice((0, 0, 1, 2)), 1, 6)
    air = clamp(int(category["min_air"]) + rng.choice((0, 0, 1, 2)), 1, 8)
    if key == "sill_board":
        water = air = 0

    hardware = hardware_requirements(key, sash_count=sash_count, pane_count=pane_count, sash_height_mm=sash_height)
    hardware_rows = [
        {"id": f"H{index + 1}", "kind": kind, "quantity": quantity}
        for index, (kind, quantity) in enumerate(sorted(hardware.items()))
        if quantity > 0
    ]

    return {
        "id": "P1",
        "name": label,
        "category": key,
        "material": profile["id"],
        "glass_material": glass["id"] if glass else "",
        "panel_material": panel["id"] if panel else "",
        "quantity": rng.randint(1, 3),
        "width_mm": width,
        "height_mm": height,
        "columns": columns,
        "rows": rows,
        "sash_count": sash_count,
        "sill_height_mm": sill_height,
        "water_tightness_grade": water,
        "air_tightness_grade": air,
        "hardware": hardware_rows,
        "corner_cleats": required_corner_cleats(key, sash_count),
        "drain_holes_per_unit": drain_per_unit,
        "drain_hole_diameter_mm": float(rng.choice((5.0, 6.0, 7.0, 8.0))),
    }


def _design(
    rng: random.Random,
    label: str,
    ordinal: int,
    materials: list[dict[str, Any]],
    item: dict[str, Any],
    wind: Mapping[str, float],
) -> dict[str, Any]:
    return {
        "contract": "design.aluminum@1.0.0",
        "vertical": "aluminum",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "install_gap_mm": 10.0,
            "saw_kerf_mm": round(rng.uniform(2.0, 4.5), 1),
            "sheet_spacing_mm": round(rng.uniform(3.0, 15.0), 1),
            "trim_mm": 10.0,
            "cut_speed_m_per_min": 12.0,
            "drill_minutes_per_hole": 0.8,
            "corner_crimp_minutes": 3.0,
            "assembly_minutes_per_sash": 12.0,
            "hardware_minutes_per_set": 6.0,
        },
        "wind": {
            "basic_wind_pressure_kn_m2": round(float(wind["basic_wind_pressure_kn_m2"]), 2),
            "height_m": float(wind["height_m"]),
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 85.0,
            "corner_cleat_each": 3.5,
            "structural_glue_per_m": 28.0,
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
    rng = random.Random(f"product-forge/aluminum/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        width = _round_step(rng, spec["w"][0], spec["w"][1], 50)
        height = _round_step(rng, spec["h"][0], spec["h"][1], 50)
        series = str(rng.choice(spec["series"]))
        wall = float(rng.choice(SERIES_SPEC[series]["wall_thicknesses"]))
        alloy = str(rng.choice(ALLOY_BY_SERIES[series]))
        profile = _profile_material(series, alloy, wall)
        face = float(SERIES_SPEC[series]["face_mm"])
        opening = str(CATEGORY_SPEC[key]["opening"])
        if key == "sill_board":
            columns = rows = 0
            cell_width = cell_height = 0.0
            maximum_width, maximum_height = width, height
        else:
            try:
                columns, rows, _, _, cell_width, cell_height = _grid(key, width, height, 10.0, face, opening)
            except DesignError as exc:
                last_error = str(exc)
                continue
            maximum_width, maximum_height, _, _ = _pane_sizes(opening, cell_width, cell_height, face, 1, columns, rows)
            if maximum_width <= 0 or maximum_height <= 0:
                last_error = "玻璃尺寸不为正"
                continue
        cells = columns * rows

        if key == "sill_board":
            sill_height = 0.0
            sash_count = 0
        elif key == "curtain_wall":
            sill_height = 0.0
            sash_count = 0
        elif key == "aluminum_door":
            sill_height = 0.0
            sash_count = rng.randint(1, min(cells, 2))
        else:
            sill_height = float(rng.choice((600, 700, 800, 900, 1000, 1100)))
            sash_count = rng.randint(1, min(cells, 2))

        if opening == "sliding":
            sash_count = 2 * cells

        max_area = maximum_width * maximum_height / 1_000_000.0
        wind_w0 = round(rng.uniform(0.30, 0.55), 2)
        wind_height = float(rng.choice((8.0, 10.0, 15.0, 20.0, 30.0, 40.0, 60.0)))
        wk = wind_pressure(wind_w0, wind_height)
        required = required_glass_thickness(max_area, wk)

        floor_level = key in ("aluminum_door", "curtain_wall") or sill_height <= 500
        large = max_area > 1.5
        if key == "sill_board":
            types: list[str] = []
        elif large:
            types = ["tempered"]
        elif floor_level:
            types = ["tempered", "laminated"]
        else:
            types = ["annealed"] if rng.random() < 0.7 else ["laminated"]
        glass_choice = None
        if key != "sill_board":
            for glass_type in types:
                for build, thickness in GLASS_CANDIDATES[glass_type]:
                    if thickness + 1e-9 >= required:
                        glass_choice = (build, thickness, glass_type)
                        break
                if glass_choice:
                    break
            if glass_choice is None:
                build, thickness = GLASS_CANDIDATES["tempered"][-1]
                glass_choice = (build, thickness, "tempered")
            build, thickness, glass_type = glass_choice
        else:
            build, thickness, glass_type = "", 0.0, ""
        sheet = (3210.0, 2250.0) if max(maximum_width, maximum_height) > 1220.0 or maximum_width > 2440.0 or maximum_height > 1220.0 else (2440.0, 1220.0)
        glass = None if key == "sill_board" else _glass_material(build, thickness, glass_type, rng, sheet)
        panel = _panel_material() if key == "sill_board" else None

        materials = [profile]
        if glass is not None:
            materials.append(glass)
        if panel is not None:
            materials.append(panel)

        item = _item(
            rng,
            key,
            label,
            profile,
            glass,
            panel,
            width,
            height,
            columns,
            rows,
            sash_count,
            cell_width,
            cell_height,
            sill_height,
        )
        design = _design(rng, label, ordinal, materials, item, {"basic_wind_pressure_kn_m2": wind_w0, "height_m": wind_height})
        ok, reason = design_passes(design)
        if ok:
            return (f"aluminum-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    item = design["items"][0]
    label = dict(CATEGORIES).get(str(item.get("category", "")), "门窗单件")
    return {"category": label, "size": f"{float(item['width_mm']):g}×{float(item['height_mm']):g}"}
