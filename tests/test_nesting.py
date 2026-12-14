"""排版：不重叠、锯缝与余量正确、纹理方向、完整性。"""

from __future__ import annotations

import random

import pytest

from core.evidence import FAIL, PASS
from core.geometry import (
    GuillotineNester,
    NestOptions,
    NestPart,
    NestResult,
    Placement,
    SheetLayout,
    SheetSpec,
    Strip,
    check_inside_sheet,
    check_no_overlap,
    check_sheet_area_balance,
)
from verticals.furniture.nesting import nest_panels

from conftest import make_design

EPS = 1e-6


def independent_violations(result: NestResult) -> list[str]:
    """不依赖 core.geometry.verify 的独立复核：逐对计算间距与边距。"""
    problems: list[str] = []
    for layout in result.sheets:
        for p in layout.placements:
            if (
                p.x < result.trim - EPS
                or p.y < result.trim - EPS
                or p.x + p.length > layout.spec.length - result.trim + EPS
                or p.y + p.width > layout.spec.width - result.trim + EPS
            ):
                problems.append(f"{p.part_id}#{p.instance} 超出可用区")
        for index, a in enumerate(layout.placements):
            for b in layout.placements[index + 1 :]:
                gap_x = max(a.x - (b.x + b.length), b.x - (a.x + a.length))
                gap_y = max(a.y - (b.y + b.width), b.y - (a.y + a.width))
                if max(gap_x, gap_y) < result.kerf - EPS:
                    problems.append(f"{a.part_id}#{a.instance} 与 {b.part_id}#{b.instance} 间距 {max(gap_x, gap_y)} < {result.kerf}")
    return problems


def random_parts(rng: random.Random, count: int) -> list[NestPart]:
    sheets = {"A": (2440, 1220), "B": (2000, 1000)}
    parts = []
    for index in range(count):
        material = rng.choice(list(sheets))
        parts.append(
            NestPart(
                id=f"P{index}",
                instance=1,
                length=round(rng.uniform(40, sheets[material][0] - 40), 1),
                width=round(rng.uniform(40, sheets[material][1] - 40), 1),
                rotatable=rng.random() < 0.7,
                material=material,
            )
        )
    return parts


@pytest.mark.parametrize("seed", range(20))
def test_random_layouts_never_overlap_and_respect_kerf_and_trim(seed):
    rng = random.Random(seed)
    parts = random_parts(rng, rng.randint(1, 40))
    sheets = [SheetSpec("A", 2440, 1220), SheetSpec("B", 2000, 1000)]
    result = GuillotineNester().nest(parts, sheets, NestOptions(kerf=rng.choice([0.0, 3.2, 4.0, 6.0]), trim=rng.choice([0.0, 5.0, 10.0])))

    assert result.unplaced == []
    assert independent_violations(result) == []
    assert sorted((p.part_id, p.instance) for layout in result.sheets for p in layout.placements) == sorted((p.id, p.instance) for p in parts)
    assert check_no_overlap(result).status == PASS
    assert check_inside_sheet(result).status == PASS
    assert check_sheet_area_balance(result).status == PASS


def test_kerf_and_trim_are_exact():
    parts = [NestPart(f"P{i}", 1, 300, 200, True, "A") for i in range(4)]
    result = GuillotineNester().nest(parts, [SheetSpec("A", 1000, 600)], NestOptions(kerf=4, trim=10))
    assert len(result.sheets) == 1
    layout = result.sheets[0]
    # 第一条从余量处开始；条内相邻件之间恰好隔一道锯缝；最后一件之后不再占锯缝
    assert [(p.x, p.y) for p in layout.placements] == [(10, 10), (314, 10), (618, 10), (10, 214)]
    assert [(s.y, s.width, s.x_start, s.x_end) for s in layout.strips] == [(10, 200, 10, 918), (214, 200, 10, 310)]


def test_last_part_may_end_exactly_at_the_usable_edge():
    result = GuillotineNester().nest([NestPart("P", 1, 980, 580, True, "A")], [SheetSpec("A", 1000, 600)], NestOptions(kerf=4, trim=10))
    (placement,) = result.sheets[0].placements
    assert (placement.x, placement.y, placement.length, placement.width) == (10, 10, 980, 580)


def test_oversized_part_is_reported_as_unplaced():
    parts = [NestPart("BIG", 1, 2500, 100, True, "A"), NestPart("OK", 1, 500, 100, True, "A")]
    result = GuillotineNester().nest(parts, [SheetSpec("A", 2440, 1220)], NestOptions(kerf=4, trim=10))
    assert [part.id for part in result.unplaced] == ["BIG"]
    assert [p.part_id for layout in result.sheets for p in layout.placements] == ["OK"]


def test_part_without_sheet_material_is_unplaced():
    result = GuillotineNester().nest([NestPart("P", 1, 100, 100, True, "Z")], [SheetSpec("A", 2440, 1220)], NestOptions(kerf=4, trim=10))
    assert result.sheets == []
    assert [part.id for part in result.unplaced] == ["P"]


def test_grain_parts_are_never_rotated():
    parts = [NestPart(f"G{i}", 1, 300, 800, False, "A") for i in range(3)]  # 宽大于长，但不可旋转
    result = GuillotineNester().nest(parts, [SheetSpec("A", 2440, 1220)], NestOptions(kerf=4, trim=10))
    placements = [p for layout in result.sheets for p in layout.placements]
    assert len(placements) == 3
    assert all((p.rotated, p.length, p.width) == (False, 300, 800) for p in placements)
    assert independent_violations(result) == []


def test_rotatable_part_uses_its_short_side_as_strip_width():
    result = GuillotineNester().nest([NestPart("P", 1, 300, 1000, True, "A")], [SheetSpec("A", 2440, 1220)], NestOptions(kerf=4, trim=10))
    (placement,) = result.sheets[0].placements
    assert (placement.rotated, placement.length, placement.width) == (True, 1000, 300)


def test_layout_is_deterministic():
    rng = random.Random(7)
    parts = random_parts(rng, 30)
    sheets = [SheetSpec("A", 2440, 1220), SheetSpec("B", 2000, 1000)]
    options = NestOptions(kerf=4, trim=10)
    first = GuillotineNester().nest(parts, sheets, options)
    second = GuillotineNester().nest(list(reversed(parts)), sheets, options)
    assert first == second


def test_furniture_nesting_expands_quantities():
    from verticals.furniture.model import load_materials
    from verticals.furniture.process import FurnitureProcessEngine

    design = make_design()
    panels = FurnitureProcessEngine().process(design, design["process"])
    result = nest_panels(panels, load_materials(design), kerf=4, trim=10)
    placed = [(p.part_id, p.instance) for layout in result.sheets for p in layout.placements]
    assert sorted(placed) == sorted((panel.id, instance) for panel in panels for instance in range(1, panel.qty + 1))
    assert independent_violations(result) == []


def _layout(placements: list[Placement], strips: list[Strip]) -> SheetLayout:
    return SheetLayout(index=0, spec=SheetSpec("A", 1000, 600), strips=strips, placements=placements)


def test_overlap_checker_detects_violations():
    strip = Strip(y=10, width=100, x_start=10, x_end=410)
    good = _layout([Placement("A", 1, 0, 0, 10, 10, 200, 100, False), Placement("B", 1, 0, 0, 214, 10, 200, 100, False)], [strip])
    assert check_no_overlap(NestResult([good], [], 4, 10)).status == PASS
    bad = _layout([Placement("A", 1, 0, 0, 10, 10, 200, 100, False), Placement("B", 1, 0, 0, 212, 10, 200, 100, False)], [strip])
    check = check_no_overlap(NestResult([bad], [], 4, 10))
    assert check.status == FAIL
    assert check.details["violations"][0]["gap_mm"] == 2.0


def test_inside_sheet_checker_detects_trim_violations():
    strip = Strip(y=5, width=100, x_start=5, x_end=205)
    bad = _layout([Placement("A", 1, 0, 0, 5, 5, 200, 100, False)], [strip])
    check = check_inside_sheet(NestResult([bad], [], 4, 10))
    assert check.status == FAIL
    assert check.measured["min_margin_mm"] == 5.0


def test_area_balance_checker_detects_negative_offcut():
    strip = Strip(y=10, width=580, x_start=10, x_end=990)
    bad = _layout(
        [Placement("A", 1, 0, 0, 10, 10, 980, 580, False), Placement("B", 1, 0, 0, 10, 10, 980, 580, False)],
        [strip],
    )
    check = check_sheet_area_balance(NestResult([bad], [], 4, 10))
    assert check.status == FAIL
    assert check.details["violations"][0]["offcut_mm2"] < 0
