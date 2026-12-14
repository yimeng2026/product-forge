"""DXF 导出：R12 结构、图层、坐标映射与流水线集成。"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest

from core.evidence import PASS, sha256_file, verify_output
from verticals.furniture.dxf import (
    LAYER_LABEL,
    LAYER_OUTLINE,
    LAYER_SHEET,
    MEDIA_TYPE,
    hole_layer,
    hole_position,
    render_sheet_dxf,
)
from verticals.furniture.model import Hole, Panel, load_materials
from verticals.furniture.nesting import nest_panels, nesting_to_dict
from verticals.furniture.process import FurnitureProcessEngine

from conftest import make_design

# 现有输出的基准摘要：改动排版图或板件清单的渲染时要同步更新
CUTLIST_CSV_SHA256 = "6d19fa08dcab2d52a73fce06bfc561e625f55622caefe69af2c1e1a6eddb065b"
NESTING_SVG_SHA256 = "fcf8ee43622a02c026837acc9ce0da7687cde84349a81e37a1203f7cedb536ce"


@pytest.fixture(scope="module")
def nesting():
    design = make_design()
    panels = FurnitureProcessEngine().process(design, design["process"])
    materials = load_materials(design)
    result = nest_panels(panels, materials, kerf=4, trim=10)
    return {panel.id: panel for panel in panels}, nesting_to_dict(result, materials, panels)


@pytest.fixture(scope="module")
def ezdxf():
    return pytest.importorskip("ezdxf", reason="按 DXF 规范复核需要 ezdxf")


def _panel(hole_view: str, length: float = 1000, width: float = 500) -> Panel:
    hole = Hole(id="h", purpose="hinge_cup", face="back", u=100, v=50, diameter=35, depth=12.5, through=False)
    return Panel(
        id="P",
        cabinet_id="C",
        role="door",
        name="门板",
        material_id="M",
        thickness=18,
        length=length,
        width=width,
        qty=1,
        grain_aligned=False,
        bands={},
        holes=(hole,),
        hole_view=hole_view,
    )


def _sheet(*placements: dict) -> dict:
    return {
        "sheet_id": "S1",
        "material_id": "M",
        "material_name": "板材",
        "length_mm": 2440,
        "width_mm": 1220,
        "grain": False,
        "strips": [],
        "placements": list(placements),
    }


def _placement(x: float, y: float, size_x: float, size_y: float, rotated: bool) -> dict:
    return {
        "part_id": "P",
        "part_name": "门板",
        "instance": 1,
        "strip": 0,
        "x_mm": x,
        "y_mm": y,
        "length_mm": size_x,
        "width_mm": size_y,
        "rotated": rotated,
        "grain_aligned": False,
    }


def _read(ezdxf, content: str, tmp_path: Path, name: str = "sheet.dxf"):
    path = tmp_path / name
    path.write_bytes(content.encode("ascii"))
    doc = ezdxf.readfile(path)
    return doc, doc.modelspace()


def _inside(circle, placement: dict, top: float) -> bool:
    x, y = circle.dxf.center.x, circle.dxf.center.y
    return placement["x_mm"] <= x <= placement["x_mm"] + placement["length_mm"] and top - placement["width_mm"] <= y <= top


def test_hole_layer_encodes_operation():
    through = Hole("h", "handle", "front", 10, 10, 5, 18, True)
    top = Hole("h", "shelf_pin", "front", 10, 10, 5, 8, False)
    bottom = Hole("h", "hinge_cup", "back", 10, 10, 35, 12.5, False)
    assert hole_layer(through) == "DRILL_THRU_D5"
    assert hole_layer(top) == "DRILL_TOP_D5_DEPTH8"
    assert hole_layer(bottom) == "DRILL_BOTTOM_D35_DEPTH12_5"
    assert max(len(hole_layer(hole)) for hole in (through, top, bottom)) <= 31
    with pytest.raises(ValueError, match="31"):
        hole_layer(Hole("h", "hinge_cup", "back", 10, 10, 1234.567, 12.345, False))


def test_hole_position_mapping():
    hole = _panel("front").holes[0]
    unrotated = _placement(10, 20, 1000, 500, False)
    rotated = _placement(10, 20, 500, 1000, True)
    # 未旋转：u 沿大板长度、v 沿宽度；DXF 的 Y 向上，所以 Y = 大板宽 − (y + v)
    assert hole_position(unrotated, _panel("back"), hole, 1220) == (110, 1150)
    # (u, v) 是正面视图时翻成正面朝上的视图：v 从另一条边量起
    assert hole_position(unrotated, _panel("front"), hole, 1220) == (110, 750)
    # 旋转件：v 沿长度、u 沿宽度
    assert hole_position(rotated, _panel("front"), hole, 1220) == (60, 1100)
    assert hole_position(rotated, _panel("back"), hole, 1220) == (460, 1100)


def test_door_holes_sit_on_the_expected_edges_in_the_front_up_view(ezdxf, tmp_path):
    """正面朝上的视图里，未旋转的竖纹门 z 沿 X、x 向下：门的左边在上、右边在下。

    左开门（铰链在左）的杯孔靠门的左边，拉手靠门的右边；右开门相反。
    杯孔中心距门边 22.5 mm、拉手孔距门边 40 mm，都按成品门计，下料尺寸各扣 1 mm 封边。
    """
    design = make_design()
    design["hardware"].append({"id": "H_HANDLE", "role": "handle", "name": "拉手", "unit": "只", "unit_price": 3.0, "hole_spacing": 96})
    panels = FurnitureProcessEngine().process(design, design["process"])
    materials = load_materials(design)
    data = nesting_to_dict(nest_panels(panels, materials, kerf=4, trim=10), materials, panels)
    by_id = {panel.id: panel for panel in panels}

    checked = 0
    for sheet in data["sheets"]:
        _, modelspace = _read(ezdxf, render_sheet_dxf(sheet, by_id, kerf=4, trim=10), tmp_path, f"{sheet['sheet_id']}.dxf")
        circles = [entity for entity in modelspace if entity.dxftype() == "CIRCLE"]
        for placement in sheet["placements"]:
            if by_id[placement["part_id"]].role != "door" or placement["rotated"]:
                continue
            checked += 1
            top = sheet["width_mm"] - placement["y_mm"]
            bottom = top - placement["width_mm"]
            left_hinged = placement["part_id"].endswith("D1")  # 测试设计里 D1 左开、D2 右开
            cup_edge, handle_edge = (top, bottom) if left_hinged else (bottom, top)
            cups = [c for c in circles if c.dxf.layer.startswith("DRILL_BOTTOM_D35") and _inside(c, placement, top)]
            handles = [c for c in circles if c.dxf.layer.startswith("DRILL_THRU") and _inside(c, placement, top)]
            assert len(cups) == 4 and len(handles) == 2
            assert all(abs(abs(c.dxf.center.y - cup_edge) - 21.5) < 1e-6 for c in cups)
            assert all(abs(abs(c.dxf.center.y - handle_edge) - 39.0) < 1e-6 for c in handles)
    assert checked == 2


def test_dxf_is_ascii_crlf_and_declares_millimetres(nesting):
    panels, data = nesting
    content = render_sheet_dxf(data["sheets"][0], panels, kerf=4, trim=10)
    content.encode("ascii")  # 不是 ASCII 就抛异常
    assert content.count("\n") == content.count("\r\n")
    assert content.startswith("999\r\n")
    assert "UNITS=mm" in content.splitlines()[1]
    assert "$INSUNITS\r\n 70\r\n4\r\n" in content
    assert "$ACADVER\r\n  1\r\nAC1009\r\n" in content
    assert content.endswith("  0\r\nENDSEC\r\n  0\r\nEOF\r\n")


@pytest.mark.filterwarnings("ignore::DeprecationWarning")  # ezdxf 内部查询用到了 pyparsing 的旧接口
def test_dxf_reads_back_as_valid_r12(nesting, ezdxf, tmp_path):
    panels, data = nesting
    for sheet in data["sheets"]:
        doc, modelspace = _read(ezdxf, render_sheet_dxf(sheet, panels, kerf=4, trim=10), tmp_path, f"{sheet['sheet_id']}.dxf")

        auditor = doc.audit()
        assert not auditor.has_errors
        assert len(auditor.fixes) == 0
        assert doc.dxfversion == "AC1009"
        assert doc.units == 4  # 毫米

        expected_layers = {LAYER_SHEET, LAYER_OUTLINE, LAYER_LABEL, "0"}
        expected_layers |= {hole_layer(hole) for placement in sheet["placements"] for hole in panels[placement["part_id"]].holes}
        assert expected_layers <= {layer.dxf.name for layer in doc.layers}

        outlines = [entity for entity in modelspace if entity.dxftype() == "POLYLINE" and entity.dxf.layer == LAYER_OUTLINE]
        circles = [entity for entity in modelspace if entity.dxftype() == "CIRCLE"]
        assert len(outlines) == len(sheet["placements"])
        assert all(polyline.is_closed for polyline in outlines)
        assert len(circles) == sum(len(panels[placement["part_id"]].holes) for placement in sheet["placements"])
        assert len([entity for entity in modelspace if entity.dxftype() == "POLYLINE" and entity.dxf.layer == LAYER_SHEET]) == 1


def test_outlines_match_placements(nesting, ezdxf, tmp_path):
    panels, data = nesting
    for sheet in data["sheets"]:
        _, modelspace = _read(ezdxf, render_sheet_dxf(sheet, panels, kerf=4, trim=10), tmp_path, f"{sheet['sheet_id']}.dxf")
        drawn = {
            frozenset((round(vertex.dxf.location.x, 3), round(vertex.dxf.location.y, 3)) for vertex in polyline.vertices)
            for polyline in modelspace
            if polyline.dxftype() == "POLYLINE" and polyline.dxf.layer == LAYER_OUTLINE
        }
        expected = set()
        for placement in sheet["placements"]:
            x, y = placement["x_mm"], placement["y_mm"]
            size_x, size_y = placement["length_mm"], placement["width_mm"]
            top, bottom = sheet["width_mm"] - y, sheet["width_mm"] - y - size_y
            expected.add(frozenset({(round(x, 3), round(bottom, 3)), (round(x + size_x, 3), round(bottom, 3)), (round(x + size_x, 3), round(top, 3)), (round(x, 3), round(top, 3))}))
        assert drawn == expected


def test_holes_match_panels(nesting, ezdxf, tmp_path):
    panels, data = nesting
    for sheet in data["sheets"]:
        _, modelspace = _read(ezdxf, render_sheet_dxf(sheet, panels, kerf=4, trim=10), tmp_path, f"{sheet['sheet_id']}.dxf")
        drawn = {
            (circle.dxf.layer, round(circle.dxf.center.x, 3), round(circle.dxf.center.y, 3), round(circle.dxf.radius, 3))
            for circle in modelspace
            if circle.dxftype() == "CIRCLE"
        }
        expected = set()
        for placement in sheet["placements"]:
            panel = panels[placement["part_id"]]
            for hole in panel.holes:
                center_x, center_y = hole_position(placement, panel, hole, sheet["width_mm"])
                expected.add((hole_layer(hole), round(center_x, 3), round(center_y, 3), round(hole.diameter / 2, 3)))
        assert drawn == expected


def test_labels_name_parts_and_stay_inside_them(nesting, ezdxf, tmp_path):
    panels, data = nesting
    for sheet in data["sheets"]:
        _, modelspace = _read(ezdxf, render_sheet_dxf(sheet, panels, kerf=4, trim=10), tmp_path, f"{sheet['sheet_id']}.dxf")
        texts = [entity for entity in modelspace if entity.dxftype() == "TEXT"]
        assert {text.dxf.layer for text in texts} == {LAYER_LABEL}
        assert {text.dxf.text for text in texts} == {f"{placement['part_id']}#{placement['instance']}" for placement in sheet["placements"]}
        for text in texts:
            placement = next(p for p in sheet["placements"] if f"{p['part_id']}#{p['instance']}" == text.dxf.text)
            assert placement["x_mm"] < text.dxf.insert.x < placement["x_mm"] + placement["length_mm"]
            assert sheet["width_mm"] - placement["y_mm"] - placement["width_mm"] < text.dxf.insert.y < sheet["width_mm"] - placement["y_mm"]


def test_part_too_small_for_a_label_gets_none(ezdxf, tmp_path):
    content = render_sheet_dxf(_sheet(_placement(10, 10, 40, 30, False)), {"P": _panel("front", 40, 30)}, kerf=4, trim=10)
    _, modelspace = _read(ezdxf, content, tmp_path)
    assert [entity for entity in modelspace if entity.dxftype() == "TEXT"] == []
    assert len([entity for entity in modelspace if entity.dxftype() == "CIRCLE"]) == 1


def test_pipeline_writes_one_dxf_per_sheet_and_records_them(sample_run, registry):
    nesting = json.loads((sample_run.out_dir / "nesting.json").read_text(encoding="utf-8"))
    names = [f"{sheet['sheet_id']}.dxf" for sheet in nesting["sheets"]]
    assert names == [f"S{index}.dxf" for index in range(1, len(nesting["sheets"]) + 1)]
    recorded = {item["name"]: item for item in sample_run.evidence["artifacts"]}
    for name in names:
        path = sample_run.out_dir / name
        assert path.is_file()
        item = recorded[name]
        assert (item["role"], item["media_type"]) == ("nesting", MEDIA_TYPE)
        assert item["sha256"] == sha256_file(path)
    manifest = json.loads((sample_run.out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert set(names) <= {item["path"] for item in manifest["items"]}
    with zipfile.ZipFile(sample_run.out_dir / "delivery.zip") as archive:
        assert set(names) <= set(archive.namelist())
    assert verify_output(sample_run.out_dir, registry).status == PASS


def test_svg_and_csv_outputs_are_unchanged(sample_run):
    assert sha256_file(sample_run.out_dir / "cutlist.csv") == CUTLIST_CSV_SHA256
    assert sha256_file(sample_run.out_dir / "nesting.svg") == NESTING_SVG_SHA256


def _report_artifact_section(report_html: str) -> str:
    return re.search(r'<section id="artifacts">.*?</section>', report_html, re.S).group(0)


def test_report_artifact_list_is_complete_and_includes_dxf(sample_run, run_design):
    section = _report_artifact_section((sample_run.out_dir / "report.html").read_text(encoding="utf-8"))
    rows = re.findall(r"<tr><td>([^<]+)</td>", section)
    assert rows, "产物清单不能为空"
    recorded = {item["name"]: item["sha256"] for item in sample_run.evidence["artifacts"]}
    # 各阶段产物逐个列出并带摘要，其后是报告写出后才生成的证据、清单与交付包
    assert rows == [name for name in recorded if name != "report.html"] + ["evidence.json", "manifest.json", "delivery.zip"]
    assert [name for name in rows if name.endswith(".dxf")] == [f"S{index}.dxf" for index in range(1, 14)]
    for name in ("cutlist.csv", "nesting.svg", "S1.dxf"):
        assert f"<td>{name}</td>" in section and f"<td>{recorded[name]}</td>" in section

    # 未通过时同样列出证据，并标明清单与交付包没有生成
    design = make_design()
    design["room"]["height"] = 1500
    failed = run_design(design)
    assert failed.verdict == "FAIL"
    failed_section = _report_artifact_section((failed.out_dir / "report.html").read_text(encoding="utf-8"))
    failed_rows = re.findall(r"<tr><td>([^<]+)</td>", failed_section)
    assert failed_rows[-3:] == ["evidence.json", "manifest.json", "delivery.zip"]
    assert failed_section.count("未生成：判定为 FAIL，未生成交付包") == 2
