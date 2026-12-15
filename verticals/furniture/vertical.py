"""家具垂直：阶段编排与平台接口实现。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.evidence import KIND_INVARIANT, failed, passed
from core.geometry import check_inside_sheet, check_no_overlap, check_sheet_area_balance
from core.pipeline import Document, RunContext, Stage, StageOutput
from core.reporting import ReportSection
from core.rules import Evaluator

from .artifacts import render_cutlist_csv, render_nesting_svg, render_quote_md
from .document import build_product_document
from .checks import (
    check_cost_conservation,
    check_hardware_complete,
    check_nesting_complete,
    check_nesting_grain,
    check_panels,
    check_usage_reported,
)
from .costing import FurnitureCostModel
from .dxf import MEDIA_TYPE as DXF_MEDIA_TYPE
from .dxf import render_sheet_dxf
from .generator import generate_specs, summarize_design
from .images import THUMBNAIL_WIDTH, render_thumbnail
from .model import load_materials
from .nesting import nest_panels, nesting_to_dict
from .process import DesignError, FurnitureProcessEngine
from .report import furniture_report_sections
from .rules import RULE_EVALUATORS

DESIGN_CONTRACT = "design.furniture@1.0.0"
CUTLIST_CONTRACT = "cutlist.furniture@1.0.0"
NESTING_CONTRACT = "nesting.furniture@1.0.0"
QUOTE_CONTRACT = "quote.furniture@1.0.0"

_HERE = Path(__file__).parent


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def stage_decompose(ctx: RunContext) -> StageOutput:
    """板件分解：设计 → 板件（含开孔与封边）。"""
    try:
        panels = FurnitureProcessEngine().process(ctx.design, ctx.design["process"])
    except DesignError as exc:
        return StageOutput(checks=[failed("INV_DESIGN_REFERENCES", KIND_INVARIANT, str(exc))])
    checks = [
        passed("INV_DESIGN_REFERENCES", KIND_INVARIANT, "设计中的板材、五金、封边引用完整"),
        check_panels(panels, ctx.design),
    ]
    artifact = ctx.write_artifact(
        "cutlist.csv", "cutlist", "text/csv", render_cutlist_csv(panels, load_materials(ctx.design))
    )
    return StageOutput(
        data=panels,
        checks=checks,
        artifacts=[artifact],
        contract_data={"panels": [panel.to_dict() for panel in panels]},
    )


def stage_nest(ctx: RunContext) -> StageOutput:
    """排版：板件 → 大板上的排版结果与排版图。"""
    (panels,) = ctx.require("panels")
    materials = load_materials(ctx.design)
    process = ctx.design["process"]
    result = nest_panels(panels, materials, float(process["kerf"]), float(process["trim"]))
    checks = [
        check_no_overlap(result),
        check_inside_sheet(result),
        check_sheet_area_balance(result),
        check_nesting_grain(result, panels),
        check_nesting_complete(result, panels),
    ]
    data = nesting_to_dict(result, materials, panels)
    artifacts = [
        ctx.write_artifact("nesting.json", "nesting", "application/json", _json(data)),
        ctx.write_artifact("nesting.svg", "nesting", "image/svg+xml", '<?xml version="1.0" encoding="UTF-8"?>\n' + render_nesting_svg(data)),
    ]
    by_id = {panel.id: panel for panel in panels}
    for sheet in data["sheets"]:
        artifacts.append(
            ctx.write_artifact(
                f"{sheet['sheet_id']}.dxf",
                "nesting",
                DXF_MEDIA_TYPE,
                render_sheet_dxf(sheet, by_id, kerf=result.kerf, trim=result.trim),
            )
        )
    return StageOutput(data=result, checks=checks, artifacts=artifacts, contract_data=data)


def stage_cost(ctx: RunContext) -> StageOutput:
    """用料与报价：板件 + 排版 → 用料汇总与报价单。"""
    panels, nesting = ctx.require("panels", "nesting")
    quote = FurnitureCostModel().cost(ctx.design, panels, nesting)
    data = quote.to_dict()
    checks = [
        check_hardware_complete(data),
        check_usage_reported(data, nesting, load_materials(ctx.design)),
        check_cost_conservation(data),
    ]
    artifacts = [
        ctx.write_artifact("quote.json", "quote", "application/json", _json(data)),
        ctx.write_artifact("quote.md", "quote", "text/markdown", render_quote_md(data)),
    ]
    return StageOutput(data=quote, checks=checks, artifacts=artifacts, contract_data=data)


class FurnitureVertical:
    name = "furniture"
    version = "1.0.0"
    title = "家具"
    input_contract = DESIGN_CONTRACT
    contract_directory = _HERE / "contracts"
    default_rule_pack = _HERE / "rules" / "furniture-dfm.yaml"

    def stages(self) -> Sequence[Stage]:
        return [
            Stage("decompose", "板件分解", "panels", stage_decompose, CUTLIST_CONTRACT),
            Stage("nest", "排版", "nesting", stage_nest, NESTING_CONTRACT),
            Stage("cost", "用料与报价", "quote", stage_cost, QUOTE_CONTRACT),
        ]

    def rule_evaluators(self) -> Mapping[str, Evaluator]:
        return RULE_EVALUATORS

    def report_sections(self, ctx: RunContext) -> Sequence[ReportSection]:
        return furniture_report_sections(ctx)

    def document(self, ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
        """Word 交付文档（可选接口）：在判定之后、报告之前生成，随证据登记并进入交付包。"""
        return build_product_document(ctx, evidence)

    def generate(self, count: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
        """规格生成器（可选接口）：返回（文件名, 设计）。同一个种子逐字节可复现。"""
        return generate_specs(count, seed)

    def summarize(self, design: Mapping[str, Any], name: str) -> Mapping[str, str]:
        """目录摘要（可选接口）：品类与整体尺寸。"""
        return summarize_design(design, name)

    def thumbnail(self, design: Mapping[str, Any], *, width: int = THUMBNAIL_WIDTH) -> bytes:
        """目录缩略图（可选接口）：柜体正视图的 PNG 字节。"""
        return render_thumbnail(design, width=width)


def get_vertical() -> FurnitureVertical:
    return FurnitureVertical()
