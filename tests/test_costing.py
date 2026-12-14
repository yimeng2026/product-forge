"""用料与成本：面积守恒、金额守恒、缺五金时不得冒充通过。"""

from __future__ import annotations

import json
from decimal import Decimal

from core.evidence import NOT_VERIFIED, PASS, verify_output
from core.geometry import sheet_area_breakdown

from conftest import checks_by_id, make_design


def quote_of(result) -> dict:
    return json.loads((result.out_dir / "quote.json").read_text(encoding="utf-8"))


def test_quote_matches_hand_calculation(run_design):
    """最小设计的报价逐项手算：

    板材 2×100 + 1×150 + 1×40 = 390.00；封边净长 18.52 m × 1.0 = 18.52；
    五金：铰链 8×5、连接件 8×1、层板托 8×0.5、滑轨 1×20 = 72.00；
    加工：开料 15×1、开孔 52×0.5、封边 18.52×1 = 59.52；组装 1×50。
    成本小计 590.04，管理费 10% = 59.00，成本合计 649.04，毛利 20% = 129.81，
    不含税价 778.85，税 13% = 101.25，报价总额 880.10。
    """
    result = run_design(make_design())
    assert result.verdict == PASS
    quote = quote_of(result)
    assert {item["material_id"]: item["sheets"] for item in quote["usage"]} == {"M18": 2, "M18G": 1, "M5": 1}
    amounts = {(line["category"], line["item_id"]): line["amount"] for line in quote["lines"]}
    assert amounts == {
        ("material", "M18"): 200.00,
        ("material", "M18G"): 150.00,
        ("material", "M5"): 40.00,
        ("edge_band", "EB1"): 18.52,
        ("hardware", "H_CONN"): 8.00,
        ("hardware", "H_HINGE"): 40.00,
        ("hardware", "H_PIN"): 4.00,
        ("hardware", "H_SLIDE"): 20.00,
        ("machining", "cutting"): 15.00,
        ("machining", "drilling"): 26.00,
        ("machining", "banding"): 18.52,
        ("assembly", "assembly"): 50.00,
    }
    assert quote["totals"] == {
        "cost_subtotal": 590.04,
        "overhead": 59.00,
        "cost_total": 649.04,
        "margin": 129.81,
        "price_excl_tax": 778.85,
        "tax": 101.25,
        "total": 880.10,
    }
    assert quote["missing_hardware"] == []


def test_material_usage_conserves_area(sample_run):
    """每种板材：板件 + 锯缝 + 余料 + 修边余量 = 大板总面积。"""
    quote = quote_of(sample_run)
    for item in quote["usage"]:
        total = (
            Decimal(str(item["parts_area_m2"]))
            + Decimal(str(item["kerf_area_m2"]))
            + Decimal(str(item["offcut_area_m2"]))
            + Decimal(str(item["trim_area_m2"]))
        )
        assert abs(total - Decimal(str(item["sheet_area_m2"]))) <= Decimal("0.000004"), item["material_id"]
        assert Decimal(str(item["offcut_area_m2"])) >= 0
        expected_sheet_area = Decimal(item["sheets"]) * Decimal(str(item["sheet_length_mm"])) * Decimal(str(item["sheet_width_mm"])) / Decimal(1_000_000)
        assert abs(Decimal(str(item["sheet_area_m2"])) - expected_sheet_area) <= Decimal("0.000001")


def test_reported_parts_area_equals_placed_parts_area(sample_run):
    nesting = json.loads((sample_run.out_dir / "nesting.json").read_text(encoding="utf-8"))
    placed: dict[str, Decimal] = {}
    for sheet in nesting["sheets"]:
        area = sum((Decimal(str(p["length_mm"])) * Decimal(str(p["width_mm"])) for p in sheet["placements"]), Decimal(0))
        placed[sheet["material_id"]] = placed.get(sheet["material_id"], Decimal(0)) + area
    for item in quote_of(sample_run)["usage"]:
        assert abs(Decimal(str(item["parts_area_m2"])) - placed[item["material_id"]] / Decimal(1_000_000)) <= Decimal("0.000001")


def test_kerf_area_equals_cut_lines(sample_run):
    """锯缝面积 = 条与条之间的纵锯 + 条内件与件之间的横截 + 末端与余料之间的锯缝（不超过余料宽度）。"""
    nesting = json.loads((sample_run.out_dir / "nesting.json").read_text(encoding="utf-8"))
    kerf = Decimal(str(nesting["kerf_mm"]))
    trim = Decimal(str(nesting["trim_mm"]))
    per_material: dict[str, Decimal] = {}
    for sheet in nesting["sheets"]:
        usable_length = Decimal(str(sheet["length_mm"])) - 2 * trim
        usable_width = Decimal(str(sheet["width_mm"])) - 2 * trim
        rip_width = Decimal(0)
        cross = Decimal(0)
        for index, strip in enumerate(sheet["strips"]):
            if index < len(sheet["strips"]) - 1:
                rip_width += kerf
            else:
                rip_width += min(kerf, max(usable_width - Decimal(str(strip["y_mm"])) - Decimal(str(strip["width_mm"])), Decimal(0)))
            count = sum(1 for p in sheet["placements"] if p["strip"] == index)
            cuts = (count - 1) * kerf + min(kerf, max(usable_length - Decimal(str(strip["x_end_mm"])), Decimal(0)))
            cross += cuts * Decimal(str(strip["width_mm"]))
        per_material[sheet["material_id"]] = per_material.get(sheet["material_id"], Decimal(0)) + rip_width * usable_length + cross
    for item in quote_of(sample_run)["usage"]:
        assert abs(Decimal(str(item["kerf_area_m2"])) - per_material[item["material_id"]] / Decimal(1_000_000)) <= Decimal("0.000001")


def test_cost_lines_sum_to_totals(sample_run):
    quote = quote_of(sample_run)
    for line in quote["lines"]:
        expected = (Decimal(str(line["quantity"])) * Decimal(str(line["unit_price"]))).quantize(Decimal("0.01"))
        assert Decimal(str(line["amount"])) == expected, line["item_id"]
    totals = {key: Decimal(str(value)) for key, value in quote["totals"].items()}
    subtotal = sum((Decimal(str(line["amount"])) for line in quote["lines"]), Decimal(0))
    assert subtotal == totals["cost_subtotal"]
    assert totals["cost_subtotal"] + totals["overhead"] == totals["cost_total"]
    assert totals["cost_total"] + totals["margin"] == totals["price_excl_tax"]
    assert totals["price_excl_tax"] + totals["tax"] == totals["total"]


def test_conservation_checks_are_recorded_as_passed(sample_run):
    checks = checks_by_id(sample_run.evidence)
    for check_id in ("INV_SHEET_AREA_BALANCE", "INV_USAGE_REPORTED", "INV_COST_CONSERVATION", "INV_HARDWARE_COMPLETE"):
        assert checks[check_id]["status"] == PASS


def test_band_waste_rate_is_applied(run_design):
    design = make_design()
    design["edge_banding"]["waste_rate"] = 0.1
    quote = quote_of(run_design(design))
    band = next(line for line in quote["lines"] if line["category"] == "edge_band")
    assert band["quantity"] == 20.372  # 18.52 m × 1.1
    assert band["amount"] == 20.37


def test_missing_hardware_is_not_verified_not_passed(run_design, registry):
    design = make_design()
    design["hardware"] = [item for item in design["hardware"] if item["role"] != "hinge"]
    result = run_design(design)
    checks = checks_by_id(result.evidence)
    assert checks["INV_HARDWARE_COMPLETE"]["status"] == NOT_VERIFIED
    assert quote_of(result)["missing_hardware"] == ["hinge"]
    assert result.verdict == NOT_VERIFIED
    assert not result.packaged
    assert not (result.out_dir / "manifest.json").exists()
    assert verify_output(result.out_dir, registry, input_path=result.out_dir.parent / "design.json").status == NOT_VERIFIED


def test_quote_markdown_shows_total_and_missing_hardware(run_design):
    design = make_design()
    design["hardware"] = [item for item in design["hardware"] if item["role"] != "connector"]
    result = run_design(design)
    text = (result.out_dir / "quote.md").read_text(encoding="utf-8")
    assert "| 报价总额 |" in text
    assert "缺少以下五金报价" in text
    assert "connector" in text


def test_area_breakdown_is_exact_for_a_known_sheet():
    from core.geometry import GuillotineNester, NestOptions, NestPart, SheetSpec

    # 一件恰好填满可用区：四周只有修边，没有锯缝，余料为 0
    result = GuillotineNester().nest([NestPart("P", 1, 980, 580, True, "A")], [SheetSpec("A", 1000, 600)], NestOptions(kerf=4, trim=10))
    areas = sheet_area_breakdown(result.sheets[0], 4, 10)
    assert (areas.sheet, areas.usable, areas.parts) == (Decimal(600000), Decimal(568400), Decimal(568400))
    assert (areas.rip_kerf, areas.cross_kerf, areas.trim, areas.offcut) == (Decimal(0), Decimal(0), Decimal(31600), Decimal(0))
    assert areas.parts + areas.kerf + areas.offcut + areas.trim == areas.sheet

    # 条后余料只有 2 mm，不足一道锯缝：锯缝只占 2 mm，其余落在修边余量里，余料不为负
    result = GuillotineNester().nest([NestPart("P", 1, 300, 578, False, "A")], [SheetSpec("A", 1000, 610)], NestOptions(kerf=4, trim=10))
    areas = sheet_area_breakdown(result.sheets[0], 4, 10)
    assert areas.rip_kerf == Decimal(2) * Decimal(980)
    assert areas.cross_kerf == Decimal(4) * Decimal(578)
    assert areas.offcut == Decimal(578200) - Decimal(173400) - Decimal(1960) - Decimal(2312)
    assert areas.offcut > 0
    assert areas.parts + areas.kerf + areas.offcut + areas.trim == areas.sheet
