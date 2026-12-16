"""办公家具垂直：阶段编排与平台接口实现。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.checks import cost_conservation
from core.evidence import KIND_INVARIANT, failed, passed
from core.fab.cost import render_quote_md
from core.fab.svg import render_nesting_svg
from core.geometry import check_inside_sheet, check_no_overlap, check_sheet_area_balance
from core.pipeline import Document, RunContext, Stage, StageOutput
from core.reporting import ReportSection
from core.rules import Evaluator

from .artifacts import render_cutlist_csv
from .checks import check_items, check_material_accounting, check_nesting_complete
from .costing import OfficeFurnitureCostModel
from .document import build_product_document
from .dxf import MEDIA_TYPE as DXF_MEDIA_TYPE
from .dxf import render_item_dxf
from .generator import generate_specs, summarize_design
from .images import THUMBNAIL_WIDTH, render_thumbnail
from .nesting import NESTING_CONTRACT, nest_items, nesting_to_dict
from .process import DesignError, OfficeFurnitureProcessEngine
from .report import officefurniture_report_sections
from .rules import RULE_EVALUATORS

DESIGN_CONTRACT = "design.officefurniture@1.0.0"
CUTLIST_CONTRACT = "cutlist.officefurniture@1.0.0"
QUOTE_CONTRACT = "quote.officefurniture@1.0.0"

_HERE = Path(__file__).parent


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def stage_decompose(ctx: RunContext) -> StageOutput:
    """拆图：设计 → 桌/柜/屏风的下料部件、开孔与五金，并写出清单与单件 DXF。"""
    try:
        items = OfficeFurnitureProcessEngine().process(ctx.design, ctx.design.get("process"))
    except DesignError as exc:
        return StageOutput(checks=[failed("INV_DESIGN_REFERENCES", KIND_INVARIANT, str(exc))])
    checks = [
        passed("INV_DESIGN_REFERENCES", KIND_INVARIANT, "设计中的材料、型材、布艺与五金参数引用完整"),
        check_items(items, ctx.design),
    ]
    artifacts = [ctx.write_artifact("cutlist.csv", "cutlist", "text/csv", render_cutlist_csv(items))]
    for item in items:
        artifacts.append(ctx.write_artifact(f"{item.id}.dxf", "part", DXF_MEDIA_TYPE, render_item_dxf(item)))
    return StageOutput(
        data=items,
        checks=checks,
        artifacts=artifacts,
        contract_data={"contract": CUTLIST_CONTRACT, "items": [item.to_dict() for item in items]},
    )


def stage_nest(ctx: RunContext) -> StageOutput:
    """排版：板材与钢件部件 → 2440×1220 标准板排版与示意图。"""
    (items,) = ctx.require("items")
    process = ctx.design["process"]
    result = nest_items(items, spacing=float(process["sheet_spacing_mm"]), trim=float(process["trim_mm"]))
    checks = [
        check_no_overlap(result),
        check_inside_sheet(result),
        check_sheet_area_balance(result),
        check_nesting_complete(result, items),
    ]
    data = nesting_to_dict(result, items)
    artifacts = [
        ctx.write_artifact("nesting.json", "nesting", "application/json", _json(data)),
        ctx.write_artifact(
            "nesting.svg",
            "nesting",
            "image/svg+xml",
            '<?xml version="1.0" encoding="UTF-8"?>\n' + render_nesting_svg(data),
        ),
    ]
    return StageOutput(data=data, checks=checks, artifacts=artifacts, contract_data=data)


def stage_cost(ctx: RunContext) -> StageOutput:
    """报价：板材面积、钢件重量、布艺、型材、五金与开料/封边/CNC/折弯/喷涂/组装工时。"""
    items, nesting = ctx.require("items", "nesting")
    quote = OfficeFurnitureCostModel().cost(ctx.design, items, nesting)
    checks = [
        check_material_accounting(quote, items, nesting),
        cost_conservation(quote),
    ]
    artifacts = [
        ctx.write_artifact("quote.json", "quote", "application/json", _json(quote)),
        ctx.write_artifact("quote.md", "quote", "text/markdown", render_quote_md(quote)),
    ]
    return StageOutput(data=quote, checks=checks, artifacts=artifacts, contract_data=quote)


class OfficeFurnitureVertical:
    name = "officefurniture"
    version = "1.0.0"
    title = "办公家具"
    input_contract = DESIGN_CONTRACT
    contract_directory = _HERE / "contracts"
    default_rule_pack = _HERE / "rules" / "officefurniture-dfm.yaml"

    def stages(self) -> Sequence[Stage]:
        return [
            Stage("decompose", "拆图与下料", "items", stage_decompose, CUTLIST_CONTRACT),
            Stage("nest", "排版", "nesting", stage_nest, NESTING_CONTRACT),
            Stage("cost", "用料与报价", "quote", stage_cost, QUOTE_CONTRACT),
        ]

    def rule_evaluators(self) -> Mapping[str, Evaluator]:
        return RULE_EVALUATORS

    def report_sections(self, ctx: RunContext) -> Sequence[ReportSection]:
        return officefurniture_report_sections(ctx)

    def document(self, ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
        return build_product_document(ctx, evidence)

    def generate(self, count: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
        return generate_specs(count, seed)

    def summarize(self, design: Mapping[str, Any], name: str) -> Mapping[str, str]:
        return summarize_design(design, name)

    def thumbnail(self, design: Mapping[str, Any], *, width: int = THUMBNAIL_WIDTH) -> bytes:
        return render_thumbnail(design, width=width)


def get_vertical() -> OfficeFurnitureVertical:
    return OfficeFurnitureVertical()
