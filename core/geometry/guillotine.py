"""通用断头锯排版器（两段式 guillotine）。

工艺模型：板材长边沿 X（也是纹理方向）。先沿 X 方向开条（rip），每条宽度等于
条内第一件在 Y 方向的尺寸；再在条内沿 X 依次横截（cross-cut）出各件。

- 余量（trim）：板材四边各留一圈，可用区 = 板材 − 2×trim。
- 锯缝（kerf）：每条占一道锯缝，条内每件占一道锯缝；最后一件之后不再额外占位。
- 纹理：不可旋转的件保持长度方向沿板材 X 方向；可旋转的件取较短边作为条宽。

算法是确定性的贪心：件按面积从大到小排队，每张板材依次开条，条内按排队顺序
放入能放下的件。它不保证最优，但结果可复现、可逐件核对。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Sequence


@dataclass(frozen=True)
class NestPart:
    id: str
    instance: int
    length: float  # 沿件自身长度方向（纹理方向）的下料尺寸
    width: float
    rotatable: bool
    material: str


@dataclass(frozen=True)
class SheetSpec:
    material: str
    length: float
    width: float


@dataclass(frozen=True)
class NestOptions:
    kerf: float
    trim: float


@dataclass(frozen=True)
class Placement:
    part_id: str
    instance: int
    sheet: int
    strip: int
    x: float
    y: float
    length: float  # 排上板材后沿 X 的尺寸
    width: float  # 排上板材后沿 Y 的尺寸
    rotated: bool


@dataclass(frozen=True)
class Strip:
    y: float
    width: float
    x_start: float
    x_end: float  # 条内最后一件的末端


@dataclass
class SheetLayout:
    index: int
    spec: SheetSpec
    strips: list[Strip] = field(default_factory=list)
    placements: list[Placement] = field(default_factory=list)


@dataclass
class NestResult:
    sheets: list[SheetLayout]
    unplaced: list[NestPart]
    kerf: float
    trim: float


@dataclass(frozen=True)
class AreaBreakdown:
    """一张板材的面积分解（mm²，精确十进制）。"""

    sheet: Decimal
    usable: Decimal
    parts: Decimal
    rip_kerf: Decimal
    cross_kerf: Decimal
    trim: Decimal
    offcut: Decimal

    @property
    def kerf(self) -> Decimal:
        return self.rip_kerf + self.cross_kerf


def _dec(value: float) -> Decimal:
    return Decimal(str(value))


_TOLERANCE = Decimal("1e-9")  # mm；坐标是浮点数，判定“是否有余料”时忽略浮点尾数


def sheet_area_breakdown(layout: SheetLayout, kerf: float, trim: float) -> AreaBreakdown:
    """按排版几何分解一张板材的面积：件 + 锯缝 + 余料 + 修边余量 = 板材面积。

    锯缝只统计落在可用区内的部分：条与条之间、条内件与件之间各一道完整锯缝；
    最后一条（最后一件）与其后余料之间的锯缝不超过余料本身的宽度——余料不足一道
    锯缝时，锯缝的其余部分落在修边余量里。
    """
    usable_length = _dec(layout.spec.length) - 2 * _dec(trim)
    usable_width = _dec(layout.spec.width) - 2 * _dec(trim)
    parts = sum((_dec(p.length) * _dec(p.width) for p in layout.placements), Decimal(0))
    per_strip = Counter(p.strip for p in layout.placements)

    rip_width = Decimal(0)
    for index, strip in enumerate(layout.strips):
        if index < len(layout.strips) - 1:
            rip_width += _dec(kerf)
        else:
            leftover = usable_width - (_dec(strip.y) + _dec(strip.width))
            if leftover > _TOLERANCE:
                rip_width += min(_dec(kerf), leftover)
    rip_kerf = rip_width * usable_length

    cross_kerf = Decimal(0)
    for index, strip in enumerate(layout.strips):
        cuts = _dec(max(per_strip[index] - 1, 0)) * _dec(kerf)
        leftover = usable_length - _dec(strip.x_end)
        if leftover > _TOLERANCE:
            cuts += min(_dec(kerf), leftover)
        cross_kerf += cuts * _dec(strip.width)

    usable = usable_length * usable_width
    return AreaBreakdown(
        sheet=_dec(layout.spec.length) * _dec(layout.spec.width),
        usable=usable,
        parts=parts,
        rip_kerf=rip_kerf,
        cross_kerf=cross_kerf,
        trim=_dec(layout.spec.length) * _dec(layout.spec.width) - usable,
        offcut=usable - parts - rip_kerf - cross_kerf,
    )


@dataclass(frozen=True)
class _Orientation:
    along: float  # 沿条方向（X）
    across: float  # 沿条宽方向（Y）
    rotated: bool


def _orient(part: NestPart) -> _Orientation:
    if part.rotatable and part.width > part.length:
        return _Orientation(along=part.width, across=part.length, rotated=True)
    return _Orientation(along=part.length, across=part.width, rotated=False)


def _queue_key(part: NestPart) -> tuple[float, float, str, int]:
    return (-part.length * part.width, -max(part.length, part.width), part.id, part.instance)


class GuillotineNester:
    def nest(self, parts: Sequence[NestPart], sheets: Sequence[SheetSpec], options: NestOptions) -> NestResult:
        if options.kerf < 0 or options.trim < 0:
            raise ValueError("锯缝与余量不能为负")
        specs = {spec.material: spec for spec in sheets}
        by_material: dict[str, list[NestPart]] = {}
        for part in parts:
            by_material.setdefault(part.material, []).append(part)

        layouts: list[SheetLayout] = []
        unplaced: list[NestPart] = []
        for material in sorted(by_material):
            queue = sorted(by_material[material], key=_queue_key)
            spec = specs.get(material)
            if spec is None:
                unplaced.extend(queue)
                continue
            while queue:
                layout, queue, rejected = self._fill_sheet(queue, spec, options, len(layouts))
                unplaced.extend(rejected)
                if layout is None:
                    unplaced.extend(queue)
                    break
                layouts.append(layout)
        unplaced.sort(key=_queue_key)
        return NestResult(sheets=layouts, unplaced=unplaced, kerf=options.kerf, trim=options.trim)

    def _fill_sheet(
        self, queue: list[NestPart], spec: SheetSpec, options: NestOptions, index: int
    ) -> tuple[SheetLayout | None, list[NestPart], list[NestPart]]:
        origin = options.trim
        x_max = spec.length - origin
        y_max = spec.width - origin
        layout = SheetLayout(index=index, spec=spec)
        rejected: list[NestPart] = []
        remaining = queue
        y = origin

        while remaining:
            seed = _orient(remaining[0])
            if seed.across > y_max - origin or seed.along > x_max - origin:
                # 任何朝向下都放不进可用区：直接判为排不下
                rejected.append(remaining[0])
                remaining = remaining[1:]
                continue
            if y + seed.across > y_max:
                break

            strip_index = len(layout.strips)
            x = origin
            x_end = origin
            next_remaining: list[NestPart] = []
            for part in remaining:
                oriented = _orient(part)
                if oriented.across > seed.across or x + oriented.along > x_max:
                    next_remaining.append(part)
                    continue
                layout.placements.append(
                    Placement(
                        part_id=part.id,
                        instance=part.instance,
                        sheet=index,
                        strip=strip_index,
                        x=x,
                        y=y,
                        length=oriented.along,
                        width=oriented.across,
                        rotated=oriented.rotated,
                    )
                )
                x += oriented.along + options.kerf
                x_end = x - options.kerf
            layout.strips.append(Strip(y=y, width=seed.across, x_start=origin, x_end=x_end))
            y += seed.across + options.kerf
            remaining = next_remaining

        if not layout.placements:
            return None, remaining, rejected
        return layout, remaining, rejected
