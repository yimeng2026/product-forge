"""家具规格生成器：按品类生成能通过规则校验的设计。

确定性：同一个种子生成的文件逐字节相同。每个规格用独立的随机序列（种子、品类、
序号），所以增删某个规格不会改变其他规格的内容。

尺寸、门数、抽屉、层板、板材与颜色都按板式家具的常见取值范围变化。抽屉高度、
层板数量、门扇数量和滑轨长度由生成器按柜体尺寸推算后回填，保证每个规格都能被
工艺引擎分解，并满足规则包里 error 级的规则（门重、层板跨度等只告警的规则尽量
避开，板材利用率由排版决定，小件可能告警）。
"""

from __future__ import annotations

import random
from typing import Any, Callable, Mapping, Sequence

CATEGORIES: tuple[tuple[str, str], ...] = (
    ("wardrobe", "衣柜"),
    ("bookcase", "书柜"),
    ("desk", "书桌"),
    ("tv_stand", "电视柜"),
    ("shoe_cabinet", "鞋柜"),
    ("sideboard", "餐边柜"),
    ("nightstand", "床头柜"),
    ("bathroom_vanity", "浴室柜"),
    ("kitchen_base", "厨房地柜"),
    ("balcony_cabinet", "阳台柜"),
)
CATEGORY_NAMES = dict(CATEGORIES)

THICKNESS = 18
BACK_THICKNESS = 5
SHEET_LENGTH = 2440
SHEET_WIDTH = 1220
DOOR_GAP = 2
DRAWER_GAP = 2
BACK_SETBACK = 16
SHELF_CLEARANCE = 20
SLIDES = (250, 300, 350, 400, 450, 500)
SLIDE_PRICES = {250: 22.0, 300: 25.0, 350: 28.0, 400: 31.0, 450: 34.0, 500: 36.0}
DOOR_WEIGHT_LIMIT = 21.0  # kg；规则包的告警线是 22 kg，留一点余量
MIN_DRAWER_FRONT = 120
MAX_DRAWER_FRONT = 300
MIN_SHELF_PITCH = 90
MAX_SHELF_SPAN = 900  # mm；规则包的告警线，超过它的宽柜不放层板（留作挂衣区）

# 板材：名称、有无纹理、大板单价（元）、密度（kg/m³）
_BOARDS: dict[str, tuple[str, bool, float, float]] = {
    "OAK": ("橡木纹", True, 215.0, 650.0),
    "WALNUT": ("胡桃木纹", True, 238.0, 640.0),
    "ASH": ("白蜡木纹", True, 205.0, 620.0),
    "TEAK": ("柚木纹", True, 228.0, 660.0),
    "GREY_OAK": ("灰橡木纹", True, 220.0, 650.0),
    "WHITE": ("白色", False, 168.0, 650.0),
    "LIGHT_GREY": ("浅灰", False, 172.0, 650.0),
    "GRAPHITE": ("石墨灰", False, 180.0, 650.0),
    "MIST_BLUE": ("雾蓝", False, 186.0, 650.0),
    "FOREST": ("墨绿", False, 190.0, 650.0),
    "CREAM": ("奶油黄", False, 182.0, 650.0),
}
_BACKS: dict[str, tuple[str, float]] = {"WHITE": ("白色背板", 60.0), "GREY": ("灰色背板", 62.0)}

# 每个品类可用的外观：（柜体板材, 门板/面板板材）
_LOOKS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "wardrobe": (("WHITE", "LIGHT_GREY", "OAK"), ("OAK", "WALNUT", "ASH", "WHITE", "MIST_BLUE", "GREY_OAK", "CREAM")),
    "bookcase": (("OAK", "WALNUT", "WHITE"), ("OAK", "WALNUT", "ASH", "TEAK", "WHITE")),
    "desk": (("OAK", "WHITE", "WALNUT"), ("OAK", "WALNUT", "ASH", "WHITE")),
    "tv_stand": (("OAK", "WALNUT", "WHITE", "GRAPHITE"), ("OAK", "WALNUT", "GREY_OAK", "WHITE", "GRAPHITE")),
    "shoe_cabinet": (("WHITE", "LIGHT_GREY"), ("OAK", "WHITE", "MIST_BLUE", "ASH", "FOREST")),
    "sideboard": (("OAK", "WALNUT", "WHITE"), ("OAK", "WALNUT", "TEAK", "CREAM", "FOREST")),
    "nightstand": (("OAK", "WALNUT", "WHITE"), ("OAK", "WALNUT", "ASH", "CREAM")),
    "bathroom_vanity": (("WHITE", "LIGHT_GREY"), ("OAK", "WHITE", "MIST_BLUE", "FOREST", "ASH")),
    "kitchen_base": (("WHITE", "LIGHT_GREY", "GRAPHITE"), ("OAK", "WHITE", "GRAPHITE", "CREAM", "MIST_BLUE")),
    "balcony_cabinet": (("WHITE", "LIGHT_GREY"), ("WHITE", "OAK", "LIGHT_GREY", "MIST_BLUE", "FOREST")),
}
_SPACES: dict[str, tuple[str, ...]] = {
    "wardrobe": ("主卧", "次卧", "儿童房", "衣帽间"),
    "bookcase": ("书房", "客厅", "儿童房"),
    "desk": ("书房", "儿童房", "卧室"),
    "tv_stand": ("客厅", "卧室"),
    "shoe_cabinet": ("玄关", "入户", "衣帽间"),
    "sideboard": ("餐厅", "客厅"),
    "nightstand": ("主卧", "次卧", "儿童房"),
    "bathroom_vanity": ("主卫", "次卫", "公卫"),
    "kitchen_base": ("厨房", "西厨", "开放厨房"),
    "balcony_cabinet": ("生活阳台", "景观阳台", "家政间"),
}
# 房间进深在柜体进深之外留多少
_ROOM_DEPTH_EXTRA: dict[str, tuple[int, ...]] = {
    "desk": (600, 900, 1200),
    "bathroom_vanity": (600, 900, 1200),
    "kitchen_base": (2400, 2800, 3200),
    "balcony_cabinet": (600, 800, 1000),
}
_DEFAULT_DEPTH_EXTRA = (300, 500, 700)


def _round_up(value: float, step: int) -> int:
    return int(-(-value // step) * step)


def _side_name(index: int, count: int) -> str:
    if count == 1:
        return "柜体"
    if index == 0:
        return "左柜"
    return "右柜" if index == count - 1 else "中柜"


def _stack(available: int, count: int, rng: random.Random) -> list[int]:
    """把可用高度分给 count 个抽屉，返回各抽屉面板高度；放不下返回空列表。"""
    room = available - DRAWER_GAP * count
    weights = [rng.choice((8, 9, 10, 11, 12)) for _ in range(count)]
    total = sum(weights)
    heights = [min(MAX_DRAWER_FRONT, room * weight // total // 10 * 10) for weight in weights]
    while sum(heights) + DRAWER_GAP * count > available:
        heights[heights.index(max(heights))] -= 10
    return heights if min(heights) >= MIN_DRAWER_FRONT else []


class _Kit:
    """一个规格的生成上下文：外观（板材与封边）、加工参数，以及按尺寸回填的柜体构造。"""

    def __init__(self, category: str, rng: random.Random) -> None:
        carcass_keys, front_keys = _LOOKS[category]
        self.category = category
        self.rng = rng
        self.carcass = rng.choice(carcass_keys)
        self.front = rng.choice(front_keys)
        self.back = rng.choice(tuple(_BACKS))
        self.kerf = rng.choice((3.2, 4.0, 4.5, 5.0))
        self.trim = rng.choice((5, 8, 10))

    # ---- 板材与封边 -------------------------------------------------------

    @staticmethod
    def band_thickness(board: str) -> float:
        return 2.0 if _BOARDS[board][1] else 1.0

    def _board(self, key: str) -> dict[str, Any]:
        name, grain, price, density = _BOARDS[key]
        return {
            "id": f"M{THICKNESS}_{key}",
            "name": f"{THICKNESS}mm {name}板",
            "thickness": THICKNESS,
            "sheet": {"length": SHEET_LENGTH, "width": SHEET_WIDTH},
            "grain": grain,
            "price_per_sheet": price,
            "density_kg_m3": density,
        }

    def _band(self, key: str) -> dict[str, Any]:
        name, grain, _, _ = _BOARDS[key]
        thickness = self.band_thickness(key)
        return {
            "id": f"EB{int(thickness)}_{key}",
            "name": f"{thickness:g}mm PVC 封边（{name}）",
            "thickness": thickness,
            "price_per_m": round(1.6 + 0.5 * thickness + (0.2 if grain else 0.0), 2),
        }

    def _hardware(self, min_front_height: int, slide_id: str | None) -> list[dict[str, Any]]:
        spacing = 160 if min_front_height >= 180 else 128 if min_front_height >= 150 else 96
        items = [{"id": "HW_HINGE", "role": "hinge", "name": "阻尼铰链", "unit": "只", "unit_price": 6.5}]
        if slide_id is not None:
            slide_length = int(slide_id.rsplit("_", 1)[1])
            items.append(
                {
                    "id": slide_id,
                    "role": "slide",
                    "name": f"三节缓冲滑轨 {slide_length}",
                    "unit": "副",
                    "unit_price": SLIDE_PRICES[slide_length],
                    "slide_length": slide_length,
                }
            )
        items += [
            {"id": "HW_PIN", "role": "shelf_pin", "name": "层板托", "unit": "粒", "unit_price": 0.3},
            {"id": "HW_CONN", "role": "connector", "name": "三合一连接件", "unit": "套", "unit_price": 0.8},
            {"id": "HW_LEG", "role": "leg", "name": "可调地脚", "unit": "只", "unit_price": 2.5},
            {
                "id": f"HW_HANDLE_{spacing}",
                "role": "handle",
                "name": f"一字拉手 {spacing}",
                "unit": "只",
                "unit_price": round(6.0 + (spacing - 96) * 0.05, 2),
                "hole_spacing": spacing,
            },
        ]
        return items

    # ---- 柜体 -------------------------------------------------------------

    def door_count(self, width: float, height: float, wanted: int) -> int:
        """门扇数：门宽不小于 250 mm、单扇不超重时取 wanted，否则退到更少的门。"""
        if not wanted:
            return 0
        order = [2, 1] if width >= 600 else [1]
        if width < 800 and self.rng.random() < 0.4:
            order = [1, 2]
        density = _BOARDS[self.front][3]
        for count in order:
            door_width = (width - (count + 1) * DOOR_GAP) / count
            weight = door_width * (height - 2 * DOOR_GAP) * THICKNESS * density / 1e9
            if door_width >= 250 and weight <= DOOR_WEIGHT_LIMIT:
                return count
        return 0

    def cabinet(
        self,
        index: int,
        name: str,
        width: float,
        depth: float,
        height: float,
        *,
        z: float = 0,
        plinth: int = 0,
        exposed_top: bool = False,
        doors: int = 0,
        drawers: int = 0,
        shelves: int = 0,
    ) -> dict[str, Any]:
        """一个柜体。门、抽屉、层板放不下时自动减少，不会留下无法分解的组合。"""
        rng = self.rng
        front = f"M{THICKNESS}_{self.front}"
        carcass: dict[str, Any] = {}
        if plinth:
            carcass["plinth_height"] = plinth
        if exposed_top:
            carcass["exposed_top"] = True

        drawer_rows: list[dict[str, Any]] = []
        if drawers:
            inner_depth = depth - self.band_thickness(self.carcass) - BACK_SETBACK - BACK_THICKNESS
            slide = next((length for length in reversed(SLIDES) if length <= inner_depth), None)
            available = height - THICKNESS - (plinth + THICKNESS + DRAWER_GAP)
            heights: list[int] = []
            while slide is not None and drawers:
                heights = _stack(available, drawers, rng)
                if heights:
                    break
                drawers -= 1
            if slide is not None and heights:
                for position, front_height in enumerate(heights, 1):
                    drawer_rows.append(
                        {
                            "id": f"DR{position}",
                            "front_height": front_height,
                            "box_height": front_height - rng.choice((20, 30, 40)),
                            "box_depth": slide - rng.choice((0, 10)),
                            "slide": f"HW_SLIDE_{slide}",
                            "front_material": front,
                            "grain": "horizontal" if _BOARDS[self.front][1] else "none",
                        }
                    )

        used = plinth + THICKNESS
        if drawer_rows:
            used += DRAWER_GAP + sum(row["front_height"] + DRAWER_GAP for row in drawer_rows) + SHELF_CLEARANCE
        shelves = max(0, min(shelves, (height - THICKNESS - used) // MIN_SHELF_PITCH - 1))
        if width - 2 * THICKNESS - 2 > MAX_SHELF_SPAN:
            shelves = 0
        if shelves:
            carcass["shelf_count"] = shelves

        door_rows: list[dict[str, Any]] = []
        door_total = self.door_count(width, height, doors)
        hinge = rng.choice(("left", "right"))
        for position in range(door_total):
            side = hinge if door_total == 1 else ("left" if position == 0 else "right")
            door_rows.append({"id": f"D{position + 1}", "hinge": side, "material": front})

        cabinet: dict[str, Any] = {
            "id": f"C{index}",
            "name": name,
            "x": 0,
            "z": z,
            "width": width,
            "depth": depth,
            "height": height,
            "material": f"M{THICKNESS}_{self.carcass}",
            "back_material": f"M{BACK_THICKNESS}_{self.back}",
            "carcass": carcass,
        }
        if door_rows:
            cabinet["doors"] = door_rows
        if drawer_rows:
            cabinet["drawers"] = drawer_rows
        return cabinet

    def line(
        self,
        specs: Sequence[tuple[str, float, int, int, int]],
        *,
        depth: float,
        height: float,
        z: float = 0,
        plinth: int = 0,
        exposed_top: bool = False,
    ) -> list[dict[str, Any]]:
        """一排柜体：specs 的每一项是（名称, 宽, 门数, 抽屉数, 层板数）。"""
        cabinets = []
        x: float = 0
        for index, (name, width, doors, drawers, shelves) in enumerate(specs, 1):
            cabinet = self.cabinet(
                index, name, width, depth, height, z=z, plinth=plinth, exposed_top=exposed_top, doors=doors, drawers=drawers, shelves=shelves
            )
            cabinet["x"] = x
            x += width
            cabinets.append(cabinet)
        return cabinets

    # ---- 整份设计 ---------------------------------------------------------

    def design(self, project: str, cabinets: Sequence[Mapping[str, Any]], door_grain: str) -> dict[str, Any]:
        rng = self.rng
        boards = [self.carcass] + ([self.front] if self.front != self.carcass else [])
        back_name, back_price = _BACKS[self.back]
        materials = [self._board(key) for key in boards]
        materials.append(
            {
                "id": f"M{BACK_THICKNESS}_{self.back}",
                "name": f"{BACK_THICKNESS}mm {back_name}",
                "thickness": BACK_THICKNESS,
                "sheet": {"length": SHEET_LENGTH, "width": SHEET_WIDTH},
                "grain": False,
                "price_per_sheet": back_price,
                "density_kg_m3": 600.0,
            }
        )
        drawers = [row for cabinet in cabinets for row in cabinet.get("drawers", [])]
        slides = sorted({row["slide"] for row in drawers})
        if len(slides) > 1:
            raise ValueError(f"一个规格只能有一种滑轨：{slides}")
        front_height = min((row["front_height"] for row in drawers), default=MIN_DRAWER_FRONT)
        if not _BOARDS[self.front][1]:
            door_grain = "none"  # 纯色板没有纹理方向
        width = max(cabinet["x"] + cabinet["width"] for cabinet in cabinets)
        depth = max(cabinet["depth"] for cabinet in cabinets)
        top = max(cabinet["z"] + cabinet["height"] for cabinet in cabinets)
        carcass_name = _BOARDS[self.carcass][0]
        front_name = _BOARDS[self.front][0]
        notes = (
            f"{len(cabinets)} 节柜体，整体 {width:g}×{depth:g}×{top:g} mm；"
            f"柜体 {carcass_name}，面板 {front_name}。"
        )
        return {
            "contract": "design.furniture@1.0.0",
            "vertical": "furniture",
            "project": {"name": project, "notes": notes},
            "room": {
                "width": _round_up(width + rng.choice((200, 400, 600, 800)), 100),
                "depth": _round_up(depth + rng.choice(_ROOM_DEPTH_EXTRA.get(self.category, _DEFAULT_DEPTH_EXTRA)), 100),
                "height": max(_round_up(top + 100, 100), 2400),
                "unit": "mm",
            },
            "materials": materials,
            "hardware": self._hardware(front_height, slides[0] if slides else None),
            "edge_banding": {
                "bands": [self._band(key) for key in boards],
                "waste_rate": rng.choice((0.08, 0.1, 0.12)),
                "defaults": {
                    "carcass_front": f"EB{int(self.band_thickness(self.carcass))}_{self.carcass}",
                    "shelf_front": f"EB{int(self.band_thickness(self.carcass))}_{self.carcass}",
                    "door": f"EB{int(self.band_thickness(self.front))}_{self.front}",
                },
            },
            "grain": {"sheet_direction": "length", "default_door": door_grain, "default_carcass": "length"},
            "process": {"kerf": self.kerf, "trim": self.trim},
            "pricing": {
                "currency": "CNY",
                "cutting_per_part": rng.choice((1.0, 1.2, 1.5)),
                "drilling_per_hole": rng.choice((0.3, 0.4, 0.5)),
                "banding_per_m": rng.choice((1.2, 1.5, 1.8)),
                "assembly_per_cabinet": rng.choice((50.0, 60.0, 80.0)),
                "overhead_rate": rng.choice((0.08, 0.1, 0.12)),
                "margin_rate": rng.choice((0.15, 0.18, 0.2, 0.22, 0.25)),
                "tax_rate": 0.13,
            },
            "cabinets": [dict(cabinet) for cabinet in cabinets],
        }


def _wardrobe(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((550, 600, 650)), rng.choice((2000, 2200, 2400))
    count = rng.choice((2, 3, 4))
    specs = [
        (_side_name(index, count), rng.choice((600, 800, 900, 1000, 1200)), 2, rng.choice((0, 0, 2, 3)), rng.randint(2, 5))
        for index in range(count)
    ]
    return kit.line(specs, depth=depth, height=height, plinth=rng.choice((80, 100))), "vertical"


def _bookcase(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((300, 350, 400)), rng.choice((1800, 2000, 2200))
    count = rng.choice((1, 2, 3))
    specs = [
        (_side_name(index, count), rng.choice((600, 800, 900)), rng.choice((0, 2)), rng.choice((0, 0, 0, 2)), rng.randint(3, 6))
        for index in range(count)
    ]
    return kit.line(specs, depth=depth, height=height, plinth=80), "vertical"


def _desk(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    pedestal = rng.choice((400, 450, 500))
    layout = rng.choice(("left", "right", "both"))
    if layout == "both":
        specs = [
            ("左抽屉柜", pedestal, 0, rng.randint(2, 4), 0),
            ("膝部柜", rng.choice((800, 900, 1000)), 0, 0, 0),
            ("右抽屉柜", pedestal, 0, rng.randint(2, 4), 0),
        ]
    else:
        knee = ("膝部柜", rng.choice((900, 1000, 1200, 1400)), 0, 0, 0)
        drawers = ("抽屉柜", pedestal, 0, rng.randint(2, 4), 0)
        specs = [drawers, knee] if layout == "left" else [knee, drawers]
    return kit.line(specs, depth=600, height=rng.choice((720, 750, 760)), exposed_top=True), "horizontal"


def _low_run(kit: _Kit, kinds: Sequence[str], *, depth: float, height: float, z: float, plinth: int) -> list[dict[str, Any]]:
    rng = kit.rng
    labels = {"door": "门柜", "drawer": "抽屉柜", "open": "开放柜"}
    specs = []
    for kind in kinds:
        width = rng.choice((600, 800, 900))
        if kind == "door":
            specs.append((labels[kind], width, 2, 0, rng.randint(0, 1)))
        elif kind == "drawer":
            specs.append((labels[kind], width, 0, rng.randint(2, 3), 0))
        else:
            specs.append((labels[kind], width, 0, 0, rng.randint(1, 2)))
    return kit.line(specs, depth=depth, height=height, z=z, plinth=plinth)


def _tv_stand(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    hung = rng.random() < 0.4
    plinth, z = (0, rng.choice((200, 250, 300))) if hung else (80, 0)
    kinds = [rng.choice(("door", "drawer", "open")) for _ in range(rng.choice((2, 3)))]
    cabinets = _low_run(kit, kinds, depth=rng.choice((400, 450)), height=rng.choice((400, 450, 500, 550)), z=z, plinth=plinth)
    return cabinets, "horizontal"


def _shoe_cabinet(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((350, 400)), rng.choice((1000, 1200, 1500, 1800))
    count = rng.choice((1, 2, 3))
    specs = [
        (_side_name(index, count), rng.choice((600, 800, 900)), 2, rng.choice((0, 0, 0, 2)), rng.randint(3, 6))
        for index in range(count)
    ]
    return kit.line(specs, depth=depth, height=height, plinth=rng.choice((80, 100))), "vertical"


def _sideboard(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((400, 450, 500)), rng.choice((800, 850, 900, 1000))
    kinds = [rng.choice(("door", "drawer", "open")) for _ in range(rng.choice((2, 3)))]
    cabinets = _low_run(kit, kinds, depth=depth, height=height, z=0, plinth=rng.choice((80, 100)))
    return cabinets, rng.choice(("vertical", "horizontal"))


def _nightstand(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    width, depth, height = rng.choice((400, 450, 500)), rng.choice((380, 400, 450)), rng.choice((450, 500, 550))
    specs = [("左床头柜", width, 0, rng.randint(2, 3), 0), ("右床头柜", width, 0, rng.randint(2, 3), 0)]
    cabinets = kit.line(specs, depth=depth, height=height)
    cabinets[1]["x"] = width + rng.choice((600, 800, 1000))  # 中间留给床
    return cabinets, "horizontal"


def _bathroom_vanity(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((450, 500, 550)), rng.choice((500, 550, 600))
    hung = rng.random() < 0.6
    plinth, z = (0, rng.choice((300, 400, 450))) if hung else (rng.choice((80, 100)), 0)
    widths = [rng.choice((600, 800, 900, 1000, 1200))] if rng.random() < 0.5 else [rng.choice((600, 800)), rng.choice((600, 800))]
    specs = []
    for index, width in enumerate(widths):
        name = _side_name(index, len(widths))
        if rng.random() < 0.5:
            specs.append((name, width, 2, 0, rng.randint(1, 2)))
        else:
            specs.append((name, width, 0, rng.randint(2, 3), 0))
    return kit.line(specs, depth=depth, height=height, z=z, plinth=plinth), "horizontal"


def _kitchen_base(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((550, 600)), rng.choice((720, 780, 800, 820))
    count = rng.choice((3, 4, 5))
    pool = (400, 450, 500, 600, 800, 900) if count < 5 else (400, 450, 500, 600)
    widths = [rng.choice(pool) for _ in range(count)]
    drawer_index = rng.randrange(count) if rng.random() < 0.7 else -1
    specs = []
    for index, width in enumerate(widths):
        name = _side_name(index, count)
        if index == drawer_index:
            specs.append((name, width, 0, 3, 0))
        else:
            specs.append((name, width, 2, 0, rng.randint(1, 2)))
    return kit.line(specs, depth=depth, height=height, plinth=100, exposed_top=True), "vertical"


def _balcony_cabinet(kit: _Kit) -> tuple[list[dict[str, Any]], str]:
    rng = kit.rng
    depth, height = rng.choice((400, 450, 500, 600)), rng.choice((1800, 2000, 2200, 2400))
    count = rng.choice((1, 2))
    specs = []
    for index in range(count):
        name = _side_name(index, count)
        width = rng.choice((600, 800, 900))
        if rng.random() < 0.7:
            specs.append((name, width, 2, rng.choice((0, 0, 2)), rng.randint(3, 5)))
        else:
            specs.append((name, width, 0, 0, rng.randint(5, 6)))
    return kit.line(specs, depth=depth, height=height, plinth=rng.choice((80, 100))), "vertical"


_RECIPES: dict[str, Callable[[_Kit], tuple[list[dict[str, Any]], str]]] = {
    "wardrobe": _wardrobe,
    "bookcase": _bookcase,
    "desk": _desk,
    "tv_stand": _tv_stand,
    "shoe_cabinet": _shoe_cabinet,
    "sideboard": _sideboard,
    "nightstand": _nightstand,
    "bathroom_vanity": _bathroom_vanity,
    "kitchen_base": _kitchen_base,
    "balcony_cabinet": _balcony_cabinet,
}


def category_of(name: str) -> str:
    """按规格文件名判断品类：<品类键>-<序号>.json 归入对应品类，其余记为“其他”。"""
    stem = name.rsplit(".", 1)[0]
    key = stem.rsplit("-", 1)[0] if "-" in stem else stem
    return CATEGORY_NAMES.get(key, "其他")


def summarize_design(design: Mapping[str, Any], name: str) -> dict[str, str]:
    """目录用的摘要：品类与整体尺寸（宽×深×高 mm）。"""
    cabinets = design["cabinets"]
    width = max(cabinet["x"] + cabinet["width"] for cabinet in cabinets)
    depth = max(cabinet["depth"] for cabinet in cabinets)
    top = max(cabinet["z"] + cabinet["height"] for cabinet in cabinets)
    return {"category": category_of(name), "size": f"{width:g}×{depth:g}×{top:g}"}


def generate_specs(count: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
    """生成 count 个规格，返回（文件名, 设计）。10 个品类尽量均分，余数按品类顺序分配。"""
    if count < 1:
        raise ValueError("数量必须为正整数")
    base, extra = divmod(count, len(CATEGORIES))
    specs: list[tuple[str, dict[str, Any]]] = []
    for position, (key, label) in enumerate(CATEGORIES):
        total = base + (1 if position < extra else 0)
        for ordinal in range(1, total + 1):
            rng = random.Random(f"product-forge/{seed}/{key}/{ordinal}")
            kit = _Kit(key, rng)
            cabinets, door_grain = _RECIPES[key](kit)
            space = rng.choice(_SPACES[key])
            design = kit.design(f"{space}{label} {ordinal:02d}", cabinets, door_grain)
            specs.append((f"{key}-{ordinal:03d}.json", design))
    return specs
