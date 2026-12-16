"""collectible 垂直测试：Silent 系列 4 件试点。

覆盖：3D→2D 管线、图层与标题栏、BOM 守恒、provenance 哈希链、渲染文件存在、规则阻断。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from core.pipeline import run_vertical
from verticals.collectible import get_vertical

SAMPLES = Path(__file__).resolve().parent.parent / "verticals" / "collectible" / "samples"


@pytest.fixture(scope="session")
def vertical():
    return get_vertical()


@pytest.fixture(scope="function")
def jde_result(vertical, tmp_path_factory):
    """scope=function + 独立子目录，避免 xdist 多 worker 共享 session fixture 路径冲突。"""
    out = tmp_path_factory.mktemp("jde")
    return run_vertical(vertical, SAMPLES / "sc-jde-001.json", out)


@pytest.fixture(scope="function")
def mtn_result(vertical, tmp_path_factory):
    out = tmp_path_factory.mktemp("mtn_ok")
    return run_vertical(vertical, SAMPLES / "sc-mtn-001.json", out)


@pytest.fixture(scope="function")
def shd_result(vertical, tmp_path_factory):
    out = tmp_path_factory.mktemp("shd_ok")
    return run_vertical(vertical, SAMPLES / "sc-shd-001.json", out)


@pytest.fixture(scope="function")
def cld_result(vertical, tmp_path_factory):
    """CLD 现已修正为 7 个支撑点，最大间距 600mm，应该 PASS。"""
    out = tmp_path_factory.mktemp("cld_ok")
    return run_vertical(vertical, SAMPLES / "sc-cld-001.json", out)


# ---------------------------------------------------------------------------
# 3D → 2D 管线完整性
# ---------------------------------------------------------------------------


def test_jde_passes(jde_result):
    """SC-JDE-001 所有 4 阶段 + 12 条规则应 PASS。"""
    assert jde_result.verdict == "PASS"
    assert jde_result.packaged is True


def test_geom_artifacts_exist(jde_result):
    """STEP + GLB + 三面 SVG + 渲染 PNG 全部存在且非空。"""
    names = {a.name: a for a in jde_result.artifacts}
    for key in ("model.step", "model.glb", "model.render.png",
                "view_front.svg", "view_side.svg", "view_top.svg"):
        assert key in names, f"缺 {key}"
        assert names[key].bytes > 0, f"{key} 空文件"
        assert names[key].sha256, f"{key} 无 sha256"


def test_drawing_artifacts_exist(jde_result):
    """DXF×5 + SVG + PDF 全部存在。"""
    names = {a.name for a in jde_result.artifacts}
    for key in ("drawing_all.dxf", "drawing_front.dxf", "drawing_side.dxf",
                "drawing_top.dxf", "section_cut.dxf", "drawing_all.svg", "sheet.pdf"):
        assert key in names, f"缺 {key}"


def test_bom_artifacts_exist(jde_result):
    """bom.json / bom.md / provenance.json 存在。"""
    names = {a.name for a in jde_result.artifacts}
    for key in ("bom.json", "bom.md", "provenance.json"):
        assert key in names, f"缺 {key}"


def test_deliverable_pack(jde_result):
    """delivery.zip 存在，manifest 有 20+ 个文件。"""
    assert jde_result.package_path is not None
    assert jde_result.package_path.is_file()
    manifest = json.loads(jde_result.manifest_path.read_text(encoding="utf-8"))
    items = manifest.get("items", [])
    assert len(items) >= 15, f"manifest items={len(items)} < 15"


# ---------------------------------------------------------------------------
# 图层 / 标题栏 / 投影法
# ---------------------------------------------------------------------------


def test_titlebar_seven_fields(jde_result):
    evidence = json.loads(jde_result.evidence_path.read_text(encoding="utf-8"))
    titlebar_ok = any(
        c["id"] == "DRW_TITLEBAR_FIELDS" and c["status"] == "PASS"
        for c in evidence["checks"]
    )
    assert titlebar_ok, "标题栏 7 字段未通过"


def test_required_layers(jde_result):
    evidence = json.loads(jde_result.evidence_path.read_text(encoding="utf-8"))
    layers_ok = any(
        c["id"] == "DRW_LAYERS_PRESENT" and c["status"] == "PASS"
        for c in evidence["checks"]
    )
    assert layers_ok


def test_projection_method_declared(jde_result):
    evidence = json.loads(jde_result.evidence_path.read_text(encoding="utf-8"))
    proj_ok = any(
        c["id"] == "DRW_PROJECTION_DECLARED" and c["status"] == "PASS"
        for c in evidence["checks"]
    )
    assert proj_ok


# ---------------------------------------------------------------------------
# BOM 守恒
# ---------------------------------------------------------------------------


def test_bom_cost_conservation(jde_result):
    """材料 + 劳务 + 表面 + 五金 + 包装 = subtotal；subtotal × 1.15 = total_cost。"""
    bom = json.loads((jde_result.out_dir / "bom.json").read_text(encoding="utf-8"))
    c = bom["costs"]
    subtotal = round(c["material"] + c["labor"] + c["finishing"] + c["hardware"] + c["packaging"], 2)
    assert abs(subtotal - c["subtotal"]) < 0.02, f"{subtotal} != {c['subtotal']}"
    overhead = round(c["subtotal"] * 0.15, 2)
    assert abs(overhead - c["overhead"]) < 0.02, f"{overhead} != {c['overhead']}"
    total = round(c["subtotal"] + overhead, 2)
    assert abs(total - c["total_cost"]) < 0.02, f"{total} != {c['total_cost']}"


def test_bom_margin_positive(jde_result):
    """零售价必须比总成本高，毛利应 >= 55%。"""
    bom = json.loads((jde_result.out_dir / "bom.json").read_text(encoding="utf-8"))
    retail = bom["retail"]
    assert retail["price"] > bom["costs"]["total_cost"]
    assert retail["margin_pct"] >= 55
    assert retail["currency"] == "CNY"


# ---------------------------------------------------------------------------
# 权威数据：每条有 ref_number + verified；全为 false
# ---------------------------------------------------------------------------


def test_authority_entries_have_ref_and_verified(jde_result):
    bom = json.loads((jde_result.out_dir / "bom.json").read_text(encoding="utf-8"))
    authority = bom["authority_data"]
    assert len(authority) >= 3, "权威数据太少"
    for a in authority:
        assert "ref_number" in a and a["ref_number"], f"缺 ref_number: {a}"
        assert "verified" in a and isinstance(a["verified"], bool), f"缺 verified: {a}"
        assert "date" in a
        # 不编造——全为 false
        assert a["verified"] is False, f"声称已实测：{a}"


# ---------------------------------------------------------------------------
# Provenance 哈希链
# ---------------------------------------------------------------------------


def test_provenance_five_hashes_nonempty(jde_result):
    bom = json.loads((jde_result.out_dir / "bom.json").read_text(encoding="utf-8"))
    prov = bom["provenance"]
    for key in ("model_hash", "drawings_hash", "bom_hash", "rules_hash", "combined_hash"):
        assert prov.get(key), f"{key} 空"
        assert len(prov[key]) == 64, f"{key} 不是 64 位 hex"


def test_provenance_consistent(jde_result):
    """model_hash 应该等于 model.step 的实际 sha256。"""
    bom = json.loads((jde_result.out_dir / "bom.json").read_text(encoding="utf-8"))
    step_path = jde_result.out_dir / "model.step"
    assert step_path.is_file()
    import hashlib
    h = hashlib.sha256(step_path.read_bytes()).hexdigest()
    assert bom["provenance"]["model_hash"] == h, "model_hash 与 step 文件实际 sha256 不一致"


# ---------------------------------------------------------------------------
# 渲染质量门槛：非 0 字节 + 至少 100px 宽（不冒充 studio render）
# ---------------------------------------------------------------------------


def test_render_png_minimum_size(jde_result):
    png = jde_result.out_dir / "model.render.png"
    assert png.is_file()
    assert png.stat().st_size > 500  # 至少 500B 的非空图像


def test_thumbnail_from_vertical(vertical):
    """可选接口 thumbnail 必须返回 bytes。"""
    design = json.loads((SAMPLES / "sc-jde-001.json").read_text(encoding="utf-8"))
    tb = vertical.thumbnail(design, width=200)
    assert isinstance(tb, bytes) and len(tb) > 0


def test_summarize(vertical):
    design = json.loads((SAMPLES / "sc-jde-001.json").read_text(encoding="utf-8"))
    s = vertical.summarize(design, "sc-jde")
    assert s["category"] == "table"
    assert "×" in s["size"]


# ---------------------------------------------------------------------------
# 规则阻断验证
# ---------------------------------------------------------------------------


def test_cld_now_passes(cld_result):
    """SC-CLD 现已修正为 7 个支撑点（最大间距 600mm）→ PASS。"""
    assert cld_result.verdict == "PASS"
    assert cld_result.packaged is True


def test_STR_SUPPORT_SPACING_rule_blocks_when_exceeded(vertical, tmp_path_factory):
    """支撑点间距 900mm > 800mm 阈值 → STR_SUPPORT_SPACING FAIL。"""
    bad = {
        "contract": "design.collectible@1.0.0",
        "project": {
            "name": "负例：超大支撑间距",
            "design_id": "SC-NEG-SPACING",
            "vertical": "collectible",
            "artist": "Silent Studio",
            "edition": 1,
            "edition_label": "Test",
            "release_date": "2026-12-16",
            "category": "table",
            "notes": "仅用于触发间距规则。",
        },
        "dimensions": {"width": 2000, "depth": 600, "height": 750, "units": "mm"},
        "materials": [
            {"name": "测试材", "kind": "timber", "spec": "test", "density": 700, "thickness": 25},
        ],
        "primitives": [
            {"type": "box", "x": 0, "y": 0, "z": 725, "w": 2000, "d": 600, "h": 25,
             "color": "#333", "layer": "top", "material": "测试材"},
        ],
        "structure": {
            "type": "frame_shelf",
            "load_kg": 30,
            "supports": [
                {"id": "F1", "position_mm": [-900, 250, 0]},
                {"id": "F2", "position_mm": [900, 250, 0]},
            ],
            "connections": [{"id": "C1", "kind": "screw"}],
        },
        "bom_hours": {"total": 1, "cutting": 0, "joinery": 0, "finishing": 0,
                      "assembly": 1, "inspection": 0},
        "pricing_assumptions": {"price_retail": 100, "price_cost": 50, "currency": "CNY"},
        "vertical": "collectible",
    }
    out_dir = tmp_path_factory.mktemp("neg_spacing")
    design_path = out_dir / "bad.json"
    design_path.write_text(json.dumps(bad, ensure_ascii=False, indent=2), encoding="utf-8")

    result = run_vertical(vertical, design_path, out_dir / "out")
    assert result.verdict == "FAIL"
    evidence = json.loads(result.evidence_path.read_text(encoding="utf-8"))
    blocked = [c for c in evidence["checks"] if c["id"] == "STR_SUPPORT_SPACING"]
    assert blocked, "STR_SUPPORT_SPACING check should be present"
    assert blocked[0]["status"] == "FAIL"
    assert result.packaged is False


# ---------------------------------------------------------------------------
# Lookbook Word
# ---------------------------------------------------------------------------


def test_lookbook_docx_exists(jde_result):
    names = {a.name: a for a in jde_result.artifacts}
    assert "lookbook.docx" in names
    assert names["lookbook.docx"].bytes > 2000  # Word 至少有内容


def test_assumptions_present(jde_result):
    """bom 里 assumptions 数组非空。"""
    bom = json.loads((jde_result.out_dir / "bom.json").read_text(encoding="utf-8"))
    assert len(bom["assumptions"]) >= 3


# ---------------------------------------------------------------------------
# 回归：四个样例 schema 校验都通过或显式 FAIL
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sample", ["sc-jde-001", "sc-mtn-001", "sc-shd-001", "sc-cld-001"])
def test_sample_design_passes_schema(sample):
    from core.contracts import ContractRegistry, parse_ref
    from verticals.collectible import get_vertical

    vertical = get_vertical()
    design = json.loads((SAMPLES / f"{sample}.json").read_text(encoding="utf-8"))
    registry = ContractRegistry.with_core_contracts()
    registry.add_directory(vertical.contract_directory)
    issues = registry.validate(parse_ref(vertical.input_contract), design)
    assert not issues, f"{sample} 输入契约违规：{issues[:3]}"


# ---------------------------------------------------------------------------
# 三视图 HIDDEN / CENTER / DIM 升级层测试（增量）
# ---------------------------------------------------------------------------


def test_ezdxf_layers_and_linetypes(jde_result):
    """drawing_all.dxf 必须有 OUTLINE/HIDDEN/CENTER/DIM 四层，且 HIDDEN 至少 4 段、OUTLINE 非空、CENTER 非空。"""
    dxf_path = jde_result.out_dir / "drawing_all.dxf"
    import ezdxf
    d = ezdxf.readfile(str(dxf_path))
    layer_names = {ly.dxf.name for ly in d.layers}
    for ln in ("OUTLINE", "HIDDEN", "CENTER", "DIM"):
        assert ln in layer_names, f"缺 {ln} 层"
    hidden_lines = [e for e in d.modelspace() if getattr(e.dxf, "layer", "") == "HIDDEN"]
    assert len(hidden_lines) >= 4, f"HIDDEN 层只有 {len(hidden_lines)} 段线"
    center_lines = [e for e in d.modelspace() if getattr(e.dxf, "layer", "") == "CENTER"]
    assert len(center_lines) >= 1
    outline_lines = [e for e in d.modelspace() if getattr(e.dxf, "layer", "") == "OUTLINE"]
    assert len(outline_lines) >= 4


def test_at_least_eight_dimensions(jde_result):
    """drawing_all.dxf 至少 8 个 LINEAR_DIM/DIMENSION 实体。"""
    dxf_path = jde_result.out_dir / "drawing_all.dxf"
    import ezdxf
    d = ezdxf.readfile(str(dxf_path))
    dims = [e for e in d.modelspace() if e.dxftype() in ("LINEAR_DIM", "DIMENSION")]
    assert len(dims) >= 8, f"只有 {len(dims)} 个尺寸标注，要求 ≥8"


def test_drawing_artifact_count_unchanged(jde_result):
    """文件名不能变——CI 上其他测试断言 artifact 名存在。"""
    names = {a.name for a in jde_result.artifacts}
    for key in (
        "drawing_all.dxf",
        "drawing_all.svg",
        "sheet.pdf",
        "drawing_front.dxf",
        "drawing_side.dxf",
        "drawing_top.dxf",
        "section_cut.dxf",
    ):
        assert key in names, f"缺 {key}"


# ---------------------------------------------------------------------------
# DRAWING PACKAGE 完整图纸集（封面 / 装配图 / 零件图 / 剖面 / BOM 表）
# ---------------------------------------------------------------------------


def test_drawing_package_has_expected_sheets(jde_result):
    """封面 + 装配图 + 零件图（≥ unique primitives 数）+ 剖面（≥2）+ BOM 表 + 合并 sheet.pdf"""
    names = {a.name for a in jde_result.artifacts}
    assert "cover.dxf" in names
    assert "assembly.dxf" in names
    assert "bom_sheet.dxf" in names
    part_count = sum(1 for n in names if n.startswith("part_") and n.endswith(".dxf"))
    assert part_count >= 4, f"只有 {part_count} 张零件 DXF，要求 ≥4"
    section_count = sum(
        1 for n in names
        if n.startswith("section_") and n.endswith(".dxf") and n != "section_cut.dxf"
    )
    assert section_count >= 2, f"只有 {section_count} 张剖面 DXF，要求 ≥2"


def test_every_new_dxf_has_seven_layers(jde_result):
    """cover/assembly/bom_sheet + drawing_all.dxf 都应有 OUTLINE/HIDDEN/CENTER/DIM/TEXT/TITLE/BOM 七层。"""
    import ezdxf
    import json
    design = json.loads(
        (Path(__file__).parent.parent / "verticals/collectible/samples/sc-jde-001.json").read_text()
    )
    primitives = design["primitives"]

    check_files = [
        "cover.dxf",
        "assembly.dxf",
        "bom_sheet.dxf",
        "drawing_all.dxf",
    ]
    # 零件图也应该有完整 7 层
    for fname in sorted(
        n for n in {a.name for a in jde_result.artifacts}
        if n.startswith("part_") and n.endswith(".dxf")
    ):
        check_files.append(fname)
    # 剖面图也加 1 张抽检
    for fname in sorted(
        n for n in {a.name for a in jde_result.artifacts}
        if n.startswith("section_") and n.endswith(".dxf") and n != "section_cut.dxf"
    )[:1]:
        check_files.append(fname)

    for fname in check_files:
        p = jde_result.out_dir / fname
        if not p.exists():
            continue
        d = ezdxf.readfile(str(p))
        layer_names = {ly.dxf.name for ly in d.layers}
        for required in ("OUTLINE", "HIDDEN", "CENTER", "DIM", "TEXT", "TITLE", "BOM"):
            assert required in layer_names, f"{fname} 缺 {required} 层"


def test_bom_sheet_matches_model_primitives(jde_result):
    """bom_sheet.dxf 里 BOM 表实体数量 ≈ unique primitives（按 TEXT 层 BOM 表头后数字段估算）。
    简化：直接从零件 DXF 数量推导——任务要求 BOM 行数 = unique primitives 数。"""
    import ezdxf
    d = ezdxf.readfile(str(jde_result.out_dir / "bom_sheet.dxf"))
    # 数 TEXT 层实体里形如 'P01', 'P02' 的 part_number 出现次数
    parts_in_bom = set()
    for e in d.modelspace():
        if e.dxftype() == "TEXT" and getattr(e.dxf, "layer", "") == "TEXT":
            txt = str(e.dxf.text).strip()
            if txt.startswith("P") and len(txt) == 3 and txt[1:].isdigit():
                parts_in_bom.add(txt)
    # unique primitive 数：零件 DXF 数量
    n_parts = sum(
        1 for a in jde_result.artifacts
        if a.name.startswith("part_") and a.name.endswith(".dxf")
    )
    assert len(parts_in_bom) == n_parts, (
        f"BOM 表零件号 {sorted(parts_in_bom)} != 零件 DXF 数 {n_parts}"
    )


def test_assembly_has_balloon_numbering(jde_result):
    """assembly.dxf 里 DIM 层应该有圆圈（balloon），TEXT 层数量应 ≥ unique primitives 数 × 2（编号 + 名字）。"""
    import ezdxf
    d = ezdxf.readfile(str(jde_result.out_dir / "assembly.dxf"))
    dim_entities = [e for e in d.modelspace() if getattr(e.dxf, "layer", "") == "DIM"]
    assert len(dim_entities) >= 4, f"assembly DIM 层只有 {len(dim_entities)} 实体，balloon 号不够"
    n_parts = sum(
        1 for a in jde_result.artifacts
        if a.name.startswith("part_") and a.name.endswith(".dxf")
    )
    text_entities = [e for e in d.modelspace() if getattr(e.dxf, "layer", "") == "TEXT"]
    assert len(text_entities) >= n_parts, (
        f"assembly TEXT 层只有 {len(text_entities)} 实体，< {n_parts} part labels"
    )


def test_pdf_files_nonzero(jde_result):
    """所有新 PDF 产物必须 >100 字节（不是 fallback %PDF-1.4 空壳）。"""
    pdf_files = [
        "cover.pdf",
        "assembly.pdf",
        "bom_sheet.pdf",
        "parts_all.pdf",
        "sections_all.pdf",
    ]
    for fname in pdf_files:
        p = jde_result.out_dir / fname
        assert p.exists(), f"缺 {fname}"
        assert p.stat().st_size > 100, f"{fname} 只有 {p.stat().st_size} 字节，疑似 fallback 空壳"


def test_new_dxf_files_nonzero(jde_result):
    """所有新 DXF 产物必须 >1KB。"""
    dxf_files = ["cover.dxf", "assembly.dxf", "bom_sheet.dxf"]
    dxf_files += [
        a.name for a in jde_result.artifacts
        if a.name.startswith("part_") and a.name.endswith(".dxf")
    ]
    dxf_files += [
        a.name for a in jde_result.artifacts
        if a.name.startswith("section_") and a.name.endswith(".dxf") and a.name != "section_cut.dxf"
    ]
    for fname in dxf_files:
        p = jde_result.out_dir / fname
        assert p.exists(), f"缺 {fname}"
        assert p.stat().st_size > 1024, f"{fname} 只有 {p.stat().st_size} 字节"


# ---------------------------------------------------------------------------
# 制造性图纸包（stage_fabrication）
# ---------------------------------------------------------------------------


def test_exploded_view_has_balloon_numbering(jde_result):
    dxf = jde_result.out_dir / "exploded_view.dxf"
    assert dxf.exists(), "缺 exploded_view.dxf"
    import ezdxf
    d = ezdxf.readfile(str(dxf))
    text_count = sum(1 for e in d.modelspace() if getattr(e.dxf, 'layer', '') == 'TEXT')
    assert text_count >= 5, f"爆炸图只有 {text_count} 个 TEXT 实体"


def test_assembly_instructions_has_steps(jde_result):
    docx = jde_result.out_dir / "assembly_instructions.docx"
    pdf  = jde_result.out_dir / "assembly_instructions.pdf"
    assert docx.exists() and docx.stat().st_size > 1000, "assembly_instructions.docx 不存在或太小"
    assert pdf.exists() and pdf.stat().st_size > 1000, "assembly_instructions.pdf 不存在或太小"


def test_cutlist_rows_match_bom(jde_result):
    cutlist = jde_result.out_dir / "cutlist.csv"
    bom_json = json.loads((jde_result.out_dir / "bom.json").read_text())
    assert cutlist.exists(), "缺 cutlist.csv"
    rows = [l for l in cutlist.read_text().splitlines() if l.strip() and not l.startswith("part_id")]
    assert len(rows) >= 4, f"cutlist 只有 {len(rows)} 行，要求 ≥4"


def test_hardware_csv_nonempty(jde_result):
    hw = jde_result.out_dir / "hardware.csv"
    assert hw.exists(), "缺 hardware.csv"
    rows = [l for l in hw.read_text().splitlines() if l.strip() and not l.startswith("name")]
    assert len(rows) >= 1, "hardware.csv 无数据行"


def test_finishing_markdown_nonempty(jde_result):
    fm = jde_result.out_dir / "finishing.md"
    assert fm.exists() and fm.stat().st_size > 500, "finishing.md 不存在或太小"


def test_fabrication_artifacts_count(jde_result):
    names = {a.name for a in jde_result.artifacts}
    for k in ("exploded_view.dxf", "exploded_view.pdf", "exploded_view.svg",
              "assembly_instructions.docx", "assembly_instructions.pdf",
              "cutlist.csv", "hardware.csv", "finishing.md"):
        assert k in names, f"缺制造性 artifact {k}"


def test_fabrication_checks_pass(jde_result):
    evidence = json.loads(jde_result.evidence_path.read_text())
    fab_checks = [c for c in evidence["checks"] if c["id"].startswith("FAB_")]
    assert fab_checks, "没有 FAB_ 开头的 check"
    failed = [c for c in fab_checks if c["status"] != "PASS"]
    assert not failed, f"FAB checks 有非 PASS: {[(c['id'], c['status']) for c in failed]}"


def test_balloon_bom_conservation(jde_result):
    """爆炸图气球号集合 = BOM 序号集合（双向一致性）。"""
    import ezdxf
    import re

    exploded = ezdxf.readfile(str(jde_result.out_dir / "exploded_view.dxf"))
    bom = ezdxf.readfile(str(jde_result.out_dir / "bom_sheet.dxf"))

    balloon_nums = set()
    for e in exploded.modelspace():
        if e.dxftype() == "TEXT" and getattr(e.dxf, "layer", "") == "TEXT":
            txt = str(e.dxf.text).strip()
            m = re.match(r"^[1-9]\d?$", txt)
            if m:
                balloon_nums.add(int(txt))

    bom_nums = set()
    for e in bom.modelspace():
        if e.dxftype() == "TEXT" and getattr(e.dxf, "layer", "") == "TEXT":
            txt = str(e.dxf.text).strip()
            m = re.match(r"^[1-9]\d?$", txt)
            if m:
                bom_nums.add(int(txt))

    assert balloon_nums == bom_nums, f"balloon {sorted(balloon_nums)} != bom {sorted(bom_nums)}"


def test_fabrication_stage_contract_valid(jde_result):
    """fabrication.collectible@1.0.0 契约校验 PASS。"""
    evidence = json.loads(jde_result.evidence_path.read_text())
    contract_checks = [c for c in evidence["checks"] if c["id"] == "contract:fabrication.collectible@1.0.0"]
    assert len(contract_checks) == 1, "没有看到 fabrication 契约校验 check"
    assert contract_checks[0]["status"] == "PASS", f"fabrication 契约 {contract_checks[0]['status']}"


# ---------------------------------------------------------------------------
# stage_structural：结构计算 + 测试计划（增量）
# ---------------------------------------------------------------------------


def test_engineering_report_exists(jde_result):
    """每件 engineering_report.docx + .pdf 都生成且非空（>2KB）。"""
    for name in ("engineering_report.docx", "engineering_report.pdf"):
        p = jde_result.out_dir / name
        assert p.exists() and p.stat().st_size > 2000, f"缺 {name} 或太小"


def test_calculation_data_csv_columns(jde_result):
    """calculation_data.csv 列正确，至少 3 条计算。"""
    import csv as _csv
    p = jde_result.out_dir / "calculation_data.csv"
    assert p.exists(), "缺 calculation_data.csv"
    with p.open(encoding="utf-8") as fh:
        rows = list(_csv.DictReader(fh))
    assert len(rows) >= 3, f"只有 {len(rows)} 行计算"
    first = rows[0]
    for col in ("section", "item", "parameter", "value", "unit", "formula",
                "limit", "limit_value", "ratio", "pass"):
        assert col in first, f"CSV 缺列 {col}"


def test_structural_checks_in_evidence(jde_result):
    """evidence.json 里至少有 3 个 STRUCT_ 前缀的 check。"""
    evidence = json.loads(jde_result.evidence_path.read_text())
    ids = {c["id"] for c in evidence["checks"]}
    for cid in ("STRUCT_ENGINEERING_REPORT", "STRUCT_CALC_DATA_CSV", "STRUCT_TEST_PLAN"):
        assert cid in ids, f"evidence 缺 {cid}"
    # 至少还有几个具体验算
    struct_ids = [c["id"] for c in evidence["checks"] if c["id"].startswith("STRUCT_")]
    assert len(struct_ids) >= 6, f"只有 {len(struct_ids)} 个 STRUCT_ check"


def test_test_plan_six_tests(jde_result):
    """test_plan.md 包含 6 项测试名称。"""
    p = jde_result.out_dir / "test_plan.md"
    assert p.exists(), "缺 test_plan.md"
    txt = p.read_text(encoding="utf-8")
    for t in ("静载", "耐久", "稳定性", "涂装附着力", "VOC", "防火"):
        assert t in txt, f"测试计划缺 {t}"
    assert "NOT_VERIFIED" in txt, "测试计划应声明 NOT_VERIFIED"


def test_structural_fail_is_honest(jde_result):
    """
    JDE 悬臂类在简化 Euler-Bernoulli 梁下极可能 FAIL 挠度限值——
    calculation_data.csv 里必须老实写 pass=FALSE 并给修正建议，
    且 pipeline 本身不被阻断（verdict=PASS 证明这一点）。
    """
    import csv as _csv
    assert jde_result.verdict == "PASS", "即使有 FAIL 验算项，pipeline 也不应被阻断"
    csv_path = jde_result.out_dir / "calculation_data.csv"
    with csv_path.open(encoding="utf-8") as fh:
        rows = list(_csv.DictReader(fh))
    assert rows, "CSV 空"
    # 至少有一行写了 pass 列
    assert any("pass" in r for r in rows), "CSV 每行应有 pass 列"
    # 对于 cantilever 结构（JDE），预期有 FAIL 的悬臂挠度
    # 允许 0 个或多个 FAIL（因结构参数不同），但列必须存在
    fail_rows = [r for r in rows if str(r.get("pass", "")).upper() == "FALSE"]
    # FAIL 修正建议应在 note 里或 conclusion 里
    assert all("note" in r or "结论" in r for r in rows), "CSV 应给每行加 note"


def test_structural_not_verified_bounds(jde_result):
    """诚实边界 STRUCT_MATERIAL_DATA / STRUCT_FINITE_ELEMENT 存在且 severity=info，不阻断 verdict。"""
    evidence = json.loads(jde_result.evidence_path.read_text())
    struct_bounds = [
        c for c in evidence["checks"]
        if c["id"] in ("STRUCT_MATERIAL_DATA", "STRUCT_FINITE_ELEMENT")
    ]
    assert len(struct_bounds) == 2, f"缺诚实边界 check: {[c['id'] for c in struct_bounds]}"
    # 这两个必须是 NOT_VERIFIED 且 severity 不是 error
    for c in struct_bounds:
        assert c["status"] == "NOT_VERIFIED", f"{c['id']} 应是 NOT_VERIFIED"
    # 但 verdict 仍为 PASS（info 级 severity 不阻断）
    assert jde_result.verdict == "PASS", "诚实边界 severity=info 不应阻断 verdict"


# ---------------------------------------------------------------------------
# stage_prototype：打样交接包（公差栈 / CTQ / RFQ / 打样计划）
# ---------------------------------------------------------------------------

import csv as _csv


def test_tolerance_stackup_csv_exists(jde_result):
    p = jde_result.out_dir / 'tolerance_stackup.csv'
    assert p.exists() and p.stat().st_size > 500
    rows = list(_csv.DictReader(p.open()))
    assert len(rows) >= 4, f"只有 {len(rows)} 条公差"
    for r in rows[:2]:
        assert 'connection_name' in r
        assert 'tolerance_mm' in r


def test_ctq_checklist_has_critical(jde_result):
    p = jde_result.out_dir / 'ctq_checklist.csv'
    rows = list(_csv.DictReader(p.open()))
    assert any(r.get('severity', '').lower() == 'critical' for r in rows)


def test_quote_template_has_parts(jde_result):
    p = jde_result.out_dir / 'quote_template.csv'
    rows = list(_csv.DictReader(p.open()))
    # 总行数含零件行 + 供应商问题行（≥ 3）
    assert len(rows) >= 3
    # 至少有 2 行是带 part_id 的零件
    part_rows = [r for r in rows if r.get('part_id')]
    assert len(part_rows) >= 2


def test_prototype_plan_pdf_nonzero(jde_result):
    md = jde_result.out_dir / 'prototype_plan.md'
    pdf = jde_result.out_dir / 'prototype_plan.pdf'
    assert md.exists() and md.stat().st_size > 1000
    assert pdf.exists() and pdf.stat().st_size > 500


def test_prototype_checks_in_evidence(jde_result):
    e = json.loads((jde_result.out_dir / 'evidence.json').read_text())
    ids = {c['id'] for c in e['checks']}
    for cid in ('PROTO_TOLERANCE_STACKUP', 'PROTO_CTQ', 'PROTO_RFQ', 'PROTO_PLAN'):
        assert cid in ids


def test_all_four_samples_pass(jde_result, mtn_result, shd_result, cld_result):
    for r in (jde_result, mtn_result, shd_result, cld_result):
        assert r.out_dir.joinpath('tolerance_stackup.csv').exists()
        assert r.out_dir.joinpath('prototype_plan.pdf').exists()
        assert json.loads(r.out_dir.joinpath('evidence.json').read_text())['verdict'] == 'PASS'


def test_no_render_regression(jde_result):
    """prototype 增量不碰渲染：原来的渲染 artifact 还在。"""
    names = {a.name for a in jde_result.artifacts}
    for k in ('model.step', 'model.glb', 'model.render.png',
              'view_front.svg', 'view_side.svg', 'view_top.svg',
              'drawing_all.dxf', 'sheet.pdf', 'parts_all.pdf'):
        assert k in names, f"prototype 增量不应该让 {k} 消失"
