"""板件分解、开孔与封边：尺寸按公式手算核对。"""

from __future__ import annotations

import copy

import pytest

from core.evidence import FAIL, NOT_VERIFIED, PASS
from verticals.furniture.model import Panel
from verticals.furniture.process import DesignError, FurnitureProcessEngine, hinge_count_for

from conftest import checks_by_id, make_design


@pytest.fixture(scope="module")
def panels() -> list[Panel]:
    design = make_design()
    return FurnitureProcessEngine().process(design, design["process"])


@pytest.fixture(scope="module")
def by_id(panels) -> dict[str, Panel]:
    return {panel.id: panel for panel in panels}


def holes(panel: Panel, purpose: str) -> list:
    return [hole for hole in panel.holes if hole.purpose == purpose]


def test_panel_count_and_quantities(panels):
    assert len(panels) == 12
    assert sum(panel.qty for panel in panels) == 15


def test_carcass_dimensions(by_id):
    # 侧板整高落地，前边 1 mm 封边，所以下料深度 = 500 − 1
    assert (by_id["C1.side.left"].length, by_id["C1.side.left"].width) == (2000, 499)
    assert (by_id["C1.side.right"].length, by_id["C1.side.right"].width) == (2000, 499)
    # 顶底板夹在侧板之间：800 − 2×18
    assert (by_id["C1.top"].length, by_id["C1.top"].width) == (764, 499)
    assert (by_id["C1.bottom"].length, by_id["C1.bottom"].width) == (764, 499)
    # 背板开槽嵌入：高度 2000 − 2×18 + 2×8，宽度 800 − 2×18 + 2×8
    assert (by_id["C1.back"].length, by_id["C1.back"].width, by_id["C1.back"].thickness) == (1980, 780, 5)
    # 层板：两侧各留 1 mm，前边内缩 20 mm 并封 1 mm 边
    assert (by_id["C1.shelf"].length, by_id["C1.shelf"].width, by_id["C1.shelf"].qty) == (762, 457, 2)


def test_door_cut_size_subtracts_band_thickness(by_id):
    # 成品门 397×1996（(800 − 3×2)/2 × (2000 − 2×2)），四周 1 mm 封边
    door = by_id["C1.door.D1"]
    assert (door.length, door.width) == (1994, 395)
    assert door.bands == {"L1": "EB1", "L2": "EB1", "W1": "EB1", "W2": "EB1"}
    assert door.grain_aligned is True


def test_hinge_cups_follow_height_table(by_id):
    left = holes(by_id["C1.door.D1"], "hinge_cup")
    right = holes(by_id["C1.door.D2"], "hinge_cup")
    assert hinge_count_for(1996) == 4
    assert len(left) == len(right) == 4
    assert [hole.u for hole in left] == [99.0, 697.667, 1296.333, 1895.0]  # 首末铰链距门上下边 100 mm
    assert all((hole.v, hole.diameter, hole.depth, hole.face, hole.through) == (21.5, 35.0, 12.5, "back", False) for hole in left)
    assert [hole.v for hole in right] == [373.5] * 4


def test_hinge_count_override(by_id):
    design = make_design()
    design["cabinets"][0]["doors"][0]["hinge_count"] = 6
    panels = {panel.id: panel for panel in FurnitureProcessEngine().process(design, design["process"])}
    assert len(holes(panels["C1.door.D1"], "hinge_cup")) == 6
    assert len(holes(panels["C1.door.D2"], "hinge_cup")) == 4


def test_hinge_plates_are_on_the_hinge_side(by_id):
    left = holes(by_id["C1.side.left"], "hinge_plate")
    right = holes(by_id["C1.side.right"], "hinge_plate")
    assert [hole.u for hole in left] == [86.0, 118.0, 684.667, 716.667, 1283.333, 1315.333, 1882.0, 1914.0]
    assert [hole.u for hole in right] == [hole.u for hole in left]
    assert all((hole.v, hole.diameter, hole.depth) == (37.0, 5.0, 11.0) for hole in left + right)


def test_shelf_pins_follow_system32(by_id):
    pins = holes(by_id["C1.side.left"], "shelf_pin")
    # 2 块层板 × 前后两排 × 每排 3 个孔（间距 32）
    assert len(pins) == 12
    assert sorted({hole.v for hole in pins}) == [37.0, 462.0]
    assert sorted({hole.u for hole in pins}) == [778.5, 810.5, 842.5, 1358.5, 1390.5, 1422.5]
    assert all((hole.diameter, hole.depth, hole.face) == (5.0, 8.0, "back") for hole in pins)


def test_drawer_parts(by_id):
    front = by_id["C1.drawer.DR1.front"]
    assert (front.length, front.width, front.grain_aligned) == (758, 198, True)  # 横纹：长度沿 x
    assert (by_id["C1.drawer.DR1.box_side"].length, by_id["C1.drawer.DR1.box_side"].width) == (400, 150)
    assert by_id["C1.drawer.DR1.box_side"].qty == 2
    assert (by_id["C1.drawer.DR1.box_inner"].length, by_id["C1.drawer.DR1.box_inner"].width) == (702, 150)
    assert by_id["C1.drawer.DR1.box_inner"].qty == 2
    bottom = by_id["C1.drawer.DR1.box_bottom"]
    assert (bottom.length, bottom.width, bottom.material_id, bottom.thickness) == (714, 376, "M5", 5)
    for side in ("left", "right"):
        assert sorted(hole.u for hole in holes(by_id[f"C1.side.{side}"], "slide")) == [89.0, 121.0]


def test_grain_flags(by_id):
    assert by_id["C1.side.left"].grain_aligned is False  # 无纹理板材
    assert by_id["C1.back"].grain_aligned is False
    assert by_id["C1.door.D1"].grain_aligned is True  # 木纹板 + 竖纹
    assert by_id["C1.drawer.DR1.front"].grain_aligned is True  # 木纹板 + 横纹


def test_hole_view_records_the_face_the_hole_coordinates_are_seen_from(by_id):
    # 左侧板外表面朝 -x：(u=z, v=y) 是正面视图；右侧板外表面朝 +x：是背面视图
    assert by_id["C1.side.left"].hole_view == "front"
    assert by_id["C1.side.right"].hole_view == "back"
    # 门与抽屉面板的坐标都按正面（朝外）取：竖纹 u=z、v=x 是背面视图，横纹 u=x、v=z 是正面视图
    assert by_id["C1.door.D1"].hole_view == "back"
    assert by_id["C1.door.D2"].hole_view == "back"
    assert by_id["C1.drawer.DR1.front"].hole_view == "front"


def test_horizontal_grain_door_swaps_length_and_width():
    design = make_design()
    design["cabinets"][0]["doors"][0]["grain"] = "horizontal"
    panels = {panel.id: panel for panel in FurnitureProcessEngine().process(design, design["process"])}
    assert (panels["C1.door.D1"].length, panels["C1.door.D1"].width) == (395, 1994)
    assert panels["C1.door.D1"].hole_view == "front"
    cups = holes(panels["C1.door.D1"], "hinge_cup")
    assert [hole.v for hole in cups] == [99.0, 697.667, 1296.333, 1895.0]
    assert all(hole.u == 21.5 for hole in cups)


def test_grain_none_allows_rotation():
    design = make_design()
    design["cabinets"][0]["doors"][0]["grain"] = "none"
    panels = {panel.id: panel for panel in FurnitureProcessEngine().process(design, design["process"])}
    assert panels["C1.door.D1"].grain_aligned is False


def test_plinth_and_exposed_top():
    design = make_design()
    design["cabinets"][0]["carcass"] = {"shelf_count": 0, "plinth_height": 100, "exposed_top": True}
    design["cabinets"][0]["drawers"] = []
    panels = {panel.id: panel for panel in FurnitureProcessEngine().process(design, design["process"])}
    assert (panels["C1.plinth"].length, panels["C1.plinth"].width) == (764, 100)
    assert panels["C1.side.left"].bands == {"L1": "EB1", "W2": "EB1"}
    assert (panels["C1.bottom"].length, panels["C1.bottom"].width) == (764, 499)
    assert (panels["C1.back"].length, panels["C1.back"].width) == (1880, 780)  # 2000 − 100 − 36 + 16


def test_handle_holes_are_drilled_when_handle_has_spacing():
    design = make_design()
    design["hardware"].append({"id": "H_HANDLE", "role": "handle", "name": "拉手", "unit": "只", "unit_price": 3.0, "hole_spacing": 96})
    panels = {panel.id: panel for panel in FurnitureProcessEngine().process(design, design["process"])}
    door_handles = holes(panels["C1.door.D1"], "handle")
    assert len(door_handles) == 2
    assert all(hole.through and hole.diameter == 5.0 for hole in door_handles)
    assert [hole.v for hole in door_handles] == [356.0, 356.0]  # 距开门侧 40 mm（成品坐标 397 − 40 = 357，扣 1 mm 封边）
    assert [hole.u for hole in door_handles] == [949.0, 1045.0]  # 拉手中心离地 1000 mm，门底离地 2 mm
    drawer_handles = holes(panels["C1.drawer.DR1.front"], "handle")
    assert [(hole.u, hole.v) for hole in drawer_handles] == [(331.0, 99.0), (427.0, 99.0)]  # 面板居中（成品坐标 380±48，扣 1 mm 封边）


def test_no_bands_means_no_edge_banding():
    design = make_design()
    design["edge_banding"]["defaults"] = {}
    panels = {panel.id: panel for panel in FurnitureProcessEngine().process(design, design["process"])}
    assert all(panel.bands == {} for panel in panels.values())
    assert (panels["C1.side.left"].length, panels["C1.side.left"].width) == (2000, 500)
    assert (panels["C1.door.D1"].length, panels["C1.door.D1"].width) == (1996, 397)


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d["cabinets"][0].update(material="NOPE"), "未定义的板材"),
        (lambda d: d["cabinets"][0].update(back_material="NOPE"), "未定义的板材"),
        (lambda d: d["cabinets"][0]["drawers"][0].update(slide="NOPE"), "未定义的五金"),
        (lambda d: d["cabinets"][0]["drawers"][0].update(slide="H_HINGE"), "不是滑轨"),
        (lambda d: d["cabinets"][0]["doors"][0].update(band="NOPE"), "未定义的封边"),
        (lambda d: d["cabinets"][0].update(doors=[{"id": "A"}, {"id": "B"}, {"id": "C"}]), "最多 2 扇"),
        (lambda d: d["cabinets"][0]["drawers"][0].update(box_depth=2000), "超过柜体内深"),
        (lambda d: d["cabinets"][0].update(height=30), "不足以容纳"),
        (lambda d: d["cabinets"].append(copy.deepcopy(d["cabinets"][0])), "柜体 id 重复"),
        (lambda d: d["hardware"].append({"id": "H2", "role": "hinge", "name": "铰链2", "unit": "只", "unit_price": 1.0}), "五金用途"),
    ],
)
def test_invalid_designs_raise_design_error(mutate, message):
    design = make_design()
    mutate(design)
    with pytest.raises(DesignError, match=message):
        FurnitureProcessEngine().process(design, design["process"])


def test_unknown_material_blocks_downstream_stages(run_design):
    design = make_design()
    design["cabinets"][0]["material"] = "NOPE"  # 契约校验查不出引用缺失，由工艺引擎拦截
    result = run_design(design)
    checks = checks_by_id(result.evidence)
    assert checks["INV_DESIGN_REFERENCES"]["status"] == FAIL
    assert checks["stage:nest"]["status"] == NOT_VERIFIED
    assert checks["stage:cost"]["status"] == NOT_VERIFIED
    assert checks["contract:nesting.furniture@1.0.0"]["status"] == NOT_VERIFIED
    assert checks["ROOM_FIT"]["status"] == PASS  # 只依赖设计的规则仍可评估
    assert checks["PANEL_MAX_LENGTH"]["status"] == NOT_VERIFIED  # 依赖板件的规则不能冒充通过
    assert result.verdict == FAIL
    assert not result.packaged
    assert not (result.out_dir / "nesting.json").exists()
    assert (result.out_dir / "cutlist.csv").exists() is False
