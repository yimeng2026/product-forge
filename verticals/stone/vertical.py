"""石材/玻璃垂直：阶段编排与平台接口实现。"""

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

from .checks import check_material_accounting, check_nesting_complete, check_pieces
from .costing import StoneCostModel
from .document import build_product_document
from .dxf import MEDIA_TYPE as DXF_MEDIA_TYPE
from .dxf import render_piece_dxf
from .generator import generate_specs, summarize_design
from .images import THUMBNAIL_WIDTH, render_thumbnail
from .nesting import NESTING_CONTRACT, nest_pieces, nesting_to_dict
from .process import DesignError, StoneProcessEngine
from .report import stone_report_sections
from .rules import RULE_EVALUATORS

DESIGN_CONTRACT = "design.stone@1.0.0"
CUTLIST_CONTRACT = "cutlist.stone@1.0.0"
QUOTE_CONTRACT = "quote.stone@1.0.0"

_HERE = Path(__file__).parent


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _cutlist_csv(pieces: Sequence[Any]) -> str:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["单件编号", "名称", "品类", "材料编号", "类型", "厚度(mm)", "数量", "宽(mm)", "高(mm)", "面积(m²)", "边缘造型", "磨边(m)", "开孔", "圆孔", "倒角", "单重(kg)"]
    )
    for piece in pieces:
        writer.writerow(
            [
                piece.id,
                piece.name,
                piece.category,
                piece.material.id,
                piece.material.kind,
                f"{piece.material.thickness:g}",
                piece.quantity,
                f"{piece.width:.1f}",
                f"{piece.height:.1f}",
                f"{piece.area_m2:.3f}",
                piece.edge_profile,
                f"{piece.profiled_length_mm / 1000:.2f}",
                len(piece.cutouts),
                len(piece.holes),
                len(piece.chamfers),
                f"{piece.weight_kg:.2f}",
            ]
        )
    return buffer.getvalue()


def stage_decompose(ctx: RunContext) -> StageOutput:
    """拆图：设计 → 单件（面积、磨边、开孔、倒角），并写出清单与单件 DXF。"""
    try:
        pieces = StoneProcessEngine().process(ctx.design, ctx.design.get("process"))
    except DesignError as exc:
        return StageOutput(checks=[failed("INV_DESIGN_REFERENCES", KIND_INVARIANT, str(exc))])
    checks = [
        passed("INV_DESIGN_REFERENCES", KIND_INVARIANT, "设计中的材料、边缘、开孔与倒角引用完整"),
        check_pieces(pieces, ctx.design),
    ]
    artifacts = [ctx.write_artifact("cutlist.csv", "cutlist", "text/csv", _cutlist_csv(pieces))]
    for piece in pieces:
        artifacts.append(ctx.write_artifact(f"{piece.id}.dxf", "part", DXF_MEDIA_TYPE, render_piece_dxf(piece)))
    return StageOutput(
        data=pieces,
        checks=checks,
        artifacts=artifacts,
        contract_data={"contract": CUTLIST_CONTRACT, "pieces": [piece.to_dict() for piece in pieces]},
    )


def stage_nest(ctx: RunContext) -> StageOutput:
    """排版：单件 → 板材排版与示意图。"""
    (pieces,) = ctx.require("pieces")
    process = ctx.design["process"]
    result = nest_pieces(pieces, spacing=float(process["spacing_mm"]), trim=float(process["trim_mm"]))
    checks = [
        check_no_overlap(result),
        check_inside_sheet(result),
        check_sheet_area_balance(result),
        check_nesting_complete(result, pieces),
    ]
    data = nesting_to_dict(result, pieces)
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
    """报价：面积、边缘米数、开孔个数与切割工时。"""
    pieces, nesting = ctx.require("pieces", "nesting")
    quote = StoneCostModel().cost(ctx.design, pieces, nesting)
    checks = [
        check_material_accounting(quote, pieces, nesting),
        cost_conservation(quote),
    ]
    artifacts = [
        ctx.write_artifact("quote.json", "quote", "application/json", _json(quote)),
        ctx.write_artifact("quote.md", "quote", "text/markdown", render_quote_md(quote)),
    ]
    return StageOutput(data=quote, checks=checks, artifacts=artifacts, contract_data=quote)


class StoneVertical:
    name = "stone"
    version = "1.0.0"
    title = "石材/玻璃"
    input_contract = DESIGN_CONTRACT
    contract_directory = _HERE / "contracts"
    default_rule_pack = _HERE / "rules" / "stone-dfm.yaml"

    def stages(self) -> Sequence[Stage]:
        return [
            Stage("decompose", "拆图与清单", "pieces", stage_decompose, CUTLIST_CONTRACT),
            Stage("nest", "排版", "nesting", stage_nest, NESTING_CONTRACT),
            Stage("cost", "用料与报价", "quote", stage_cost, QUOTE_CONTRACT),
        ]

    def rule_evaluators(self) -> Mapping[str, Evaluator]:
        return RULE_EVALUATORS

    def report_sections(self, ctx: RunContext) -> Sequence[ReportSection]:
        return stone_report_sections(ctx)

    def document(self, ctx: RunContext, evidence: Mapping[str, Any]) -> Document:
        return build_product_document(ctx, evidence)

    def generate(self, count: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
        return generate_specs(count, seed)

    def summarize(self, design: Mapping[str, Any], name: str) -> Mapping[str, str]:
        return summarize_design(design, name)

    def thumbnail(self, design: Mapping[str, Any], *, width: int = THUMBNAIL_WIDTH) -> bytes:
        return render_thumbnail(design, width=width)


def get_vertical() -> StoneVertical:
    return StoneVertical()
