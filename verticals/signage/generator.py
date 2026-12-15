"""标识/亚克力规格生成器：10 个品类，固定种子可复现，生成后用真实规则包自检。"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from core.contracts import ContractRegistry
from core.evidence import ERROR, FAIL
from core.rules import RuleContext, RuleEngine, load_rule_pack

from .model import RADIUS_FACTOR, DesignError
from .process import SignageProcessEngine
from .rules import RULE_EVALUATORS

_HERE = Path(__file__).parent
_MAX_ATTEMPTS = 60

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("channel_letter", "发光字"),
    ("lightbox", "灯箱"),
    ("wayfinding", "导视牌"),
    ("door_plate", "门牌"),
    ("display_board", "展板"),
    ("acrylic_stand", "亚克力展示架"),
    ("sign_plate", "标识牌"),
    ("letter_sign", "字牌"),
    ("table_card", "台卡"),
    ("hang_tag", "吊牌"),
)

THICKNESS_BY_KIND = {"acrylic": (3.0, 5.0, 8.0, 10.0), "pvc": (5.0, 10.0), "acp": (3.0,), "stainless": (1.0, 1.2)}
PRICE_BY_KIND = {"acrylic": 260.0, "pvc": 120.0, "acp": 180.0, "stainless": 420.0}
SHEET_BY_KIND = {"acrylic": (2440.0, 1220.0), "pvc": (2440.0, 1220.0), "acp": (2440.0, 1220.0), "stainless": (2500.0, 1250.0)}

# w/h：主面宽高范围；kinds：可选材料；thickness：可选板厚（None 表示按材料全用）；
# text：字高范围（None 表示无文字）；engrave：雕刻深度范围；uv：UV 覆盖率；
# led：LED 数量范围；bends：折弯边数量；holes：孔数范围；glue：粘接长度范围；qty：数量范围
SPECS: dict[str, dict[str, Any]] = {
    "channel_letter": dict(w=(200, 600), h=(200, 600), kinds=("acrylic",), thickness=(8.0, 10.0), text=(150, 400), engrave=None, uv=None, led=(20, 60), bends=0, holes=(0, 1), glue=None, qty=(1, 4)),
    "lightbox": dict(w=(600, 1500), h=(300, 800), kinds=("acrylic",), thickness=(8.0, 10.0), text=None, engrave=None, uv=0.85, led=(30, 100), bends=0, holes=(0, 0), glue=None, qty=(1, 2)),
    "wayfinding": dict(w=(400, 1200), h=(200, 600), kinds=("acrylic", "acp"), thickness=None, text=None, engrave=(1.0, 1.6), uv=0.5, led=None, bends=0, holes=(2, 4), glue=None, qty=(1, 3)),
    "door_plate": dict(w=(150, 400), h=(80, 200), kinds=("acrylic",), thickness=(3.0, 5.0), text=(40, 80), engrave=(1.0, 1.5), uv=None, led=None, bends=0, holes=(2, 2), glue=None, qty=(1, 6)),
    "display_board": dict(w=(600, 1200), h=(800, 2000), kinds=("acp", "pvc"), thickness=None, text=None, engrave=None, uv=0.9, led=None, bends=0, holes=(4, 4), glue=None, qty=(1, 1)),
    "acrylic_stand": dict(w=(200, 500), h=(150, 400), kinds=("acrylic",), thickness=(3.0, 5.0), text=None, engrave=None, uv=None, led=None, bends=3, holes=(0, 0), glue=(150, 300), qty=(1, 2)),
    "sign_plate": dict(w=(300, 800), h=(150, 500), kinds=("acrylic", "acp"), thickness=None, text=None, engrave=(1.2, 2.0), uv=None, led=None, bends=0, holes=(2, 4), glue=None, qty=(1, 2)),
    "letter_sign": dict(w=(150, 500), h=(150, 500), kinds=("acrylic",), thickness=(5.0, 5.0), text=(100, 260), engrave=None, uv=None, led=None, bends=0, holes=(0, 1), glue=None, qty=(1, 4)),
    "table_card": dict(w=(150, 300), h=(100, 200), kinds=("acrylic",), thickness=(3.0, 3.0), text=None, engrave=None, uv=0.6, led=None, bends=2, holes=(0, 0), glue=None, qty=(2, 6)),
    "hang_tag": dict(w=(80, 200), h=(50, 120), kinds=("acrylic",), thickness=(3.0, 3.0), text=(25, 45), engrave=None, uv=None, led=None, bends=0, holes=(1, 1), glue=None, qty=(5, 20)),
}

_PACK = None


def _rule_pack():
    global _PACK
    if _PACK is None:
        registry = ContractRegistry.with_core_contracts()
        registry.add_directory(_HERE / "contracts")
        _PACK = load_rule_pack(_HERE / "rules" / "signage-dfm.yaml", registry)
    return _PACK


def design_passes(design: Mapping[str, Any]) -> tuple[bool, str]:
    try:
        items = SignageProcessEngine().process(design)
    except DesignError as exc:
        return False, str(exc)
    checks = RuleEngine(RULE_EVALUATORS).evaluate(_rule_pack(), RuleContext(design=design, data={"items": items}))
    for check in checks:
        if check.status == FAIL and check.severity == ERROR:
            return False, check.message
    return True, ""


def _material(rng: random.Random, spec: Mapping[str, Any]) -> dict[str, Any]:
    kind = rng.choice(spec["kinds"])
    options = [value for value in THICKNESS_BY_KIND[kind] if spec["thickness"] is None or value in spec["thickness"]]
    thickness = rng.choice(options)
    length, width = SHEET_BY_KIND[kind]
    label = {"acrylic": "亚克力", "pvc": "PVC", "acp": "铝塑板", "stainless": "不锈钢"}[kind]
    return {
        "id": f"{kind}-{thickness:g}",
        "name": f"{label} {thickness:g} mm",
        "kind": kind,
        "thickness": thickness,
        "sheet": {"length": length, "width": width},
        "price_per_m2": PRICE_BY_KIND[kind],
    }


def _bends(rng: random.Random, count: int, width: float, height: float, *, thickness: float, radius: float) -> list[dict[str, Any]]:
    if count <= 0:
        return []
    edges = rng.sample(["left", "right", "top", "bottom"], min(count, 4))
    lowest = max(10, int(math.ceil(radius + thickness + 1.0)))
    bends = []
    for index, edge in enumerate(edges, start=1):
        limit = width if edge in ("left", "right") else height
        max_flange = max(lowest, min(60, int(limit * 0.4)))
        height_mm = float(rng.randint(lowest, max_flange))
        bends.append({"id": f"B{index}", "edge": edge, "height_mm": height_mm, "angle_deg": 90.0})
    return bends


def _holes(rng: random.Random, count: int, width: float, height: float) -> list[dict[str, Any]]:
    if count <= 0:
        return []
    diameter = float(rng.choice([4.0, 5.0, 6.0, 8.0, 10.0]))
    margin = 30.0 + diameter / 2
    holes = []
    for index in range(count):
        x = margin + (width - 2 * margin) * (index / max(1, count - 1)) if count > 1 else width / 2
        y = height - margin
        holes.append({"id": f"H{index + 1}", "x_mm": round(x, 1), "y_mm": round(y, 1), "diameter_mm": diameter})
    return holes


def _item(rng: random.Random, key: str, label: str, spec: Mapping[str, Any], material: Mapping[str, Any]) -> dict[str, Any]:
    width = float(rng.randrange(spec["w"][0] // 10, spec["w"][1] // 10 + 1) * 10)
    height = float(rng.randrange(spec["h"][0] // 10, spec["h"][1] // 10 + 1) * 10)
    thickness = float(material["thickness"])

    text_height = 0.0
    stroke = 0.0
    if spec["text"] is not None:
        text_height = float(rng.randrange(spec["text"][0] // 5, spec["text"][1] // 5 + 1) * 5)
        stroke = round(max(2.0, 0.6 * thickness, text_height * rng.uniform(0.06, 0.1)), 1)

    engrave_depth = 0.0
    engrave_length = 0.0
    if spec["engrave"] is not None:
        engrave_depth = round(rng.uniform(*spec["engrave"]) * 10) / 10
        engrave_length = round(text_height * 6 if text_height else width * 2.2, 1)

    uv_area = 0.0
    if spec["uv"] is not None:
        uv_area = round(width * height * float(spec["uv"]) * rng.uniform(0.9, 1.0) / 1_000_000, 6)

    led = None
    if spec["led"] is not None:
        led = {
            "count": rng.randint(*spec["led"]),
            "channel_width_mm": float(rng.choice([8.0, 10.0, 12.0])),
            "channel_depth_mm": round(min(6.0, 0.8 * thickness) * 10) / 10,
        }

    glue = 0.0
    if spec["glue"] is not None:
        glue = round(rng.uniform(*spec["glue"]), 1)

    raw = {
        "id": "P1",
        "name": label,
        "category": label,
        "material": material["id"],
        "quantity": rng.randint(*spec["qty"]),
        "width_mm": width,
        "height_mm": height,
        "text_height_mm": text_height,
        "stroke_width_mm": stroke,
        "engrave_depth_mm": engrave_depth,
        "engrave_length_mm": engrave_length,
        "uv_area_m2": uv_area,
        "glue_length_mm": glue,
        "bends": _bends(
            rng,
            int(spec["bends"]),
            width,
            height,
            thickness=thickness,
            radius=RADIUS_FACTOR.get(material["kind"], 1.0) * thickness,
        ),
        "holes": _holes(rng, rng.randint(*spec["holes"]), width, height),
    }
    if led is not None:
        raw["led"] = led
    return raw


def _design(rng: random.Random, label: str, ordinal: int, material: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "contract": "design.signage@1.0.0",
        "vertical": "signage",
        "project": {"name": f"{label} {ordinal:02d}", "notes": "由 forge generate 按固定种子生成"},
        "process": {
            "beam_kerf_mm": 0.2,
            "spacing_mm": round(rng.uniform(3.0, 8.0), 1),
            "trim_mm": 10.0,
            "cut_speed_m_per_min": 8.0,
            "engrave_speed_m_per_min": 2.5,
            "uv_area_per_min": 1.2,
            "bend_minutes_per_line": 1.5,
            "led_minutes_per_unit": 0.4,
            "glue_minutes_per_m": 3.0,
        },
        "pricing": {
            "currency": "CNY",
            "labor_rate_per_hour": 80.0,
            "uv_per_m2": 55.0,
            "led_price": 1.8,
            "setup_per_item": 8.0,
            "overhead_rate": 0.08,
            "margin_rate": 0.15,
            "tax_rate": 0.13,
        },
        "materials": [material],
        "items": items,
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
    rng = random.Random(f"product-forge/signage/{seed}/{key}/{ordinal}")
    spec = SPECS[key]
    last_error = ""
    for _ in range(_MAX_ATTEMPTS):
        material = _material(rng, spec)
        item = _item(rng, key, label, spec, material)
        design = _design(rng, label, ordinal, material, [item])
        ok, reason = design_passes(design)
        if ok:
            return (f"signage-{key}-{ordinal:03d}.json", design)
        last_error = reason
    raise RuntimeError(f"{label} {ordinal:02d} 生成 {_MAX_ATTEMPTS} 次仍不满足规则：{last_error}")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    items = design["items"]
    width = max(float(item["width_mm"]) for item in items)
    height = max(float(item["height_mm"]) for item in items)
    return {"category": str(items[0].get("category", "标识件")), "size": f"{width:g}×{height:g}"}
