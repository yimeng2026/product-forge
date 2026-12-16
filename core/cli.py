"""命令行入口。

    forge run INPUT --out DIR [--rules PACK] [--vertical NAME]
    forge verify OUT_DIR [--input PATH] [--rules PACK]
    forge batch SPECS_DIR --out DIR [--rules PACK] [--vertical NAME] [--jobs N]
    forge generate --count N --seed S --out DIR [--vertical NAME]
    forge catalog BATCH_DIR
    forge pack-docs BATCH_DIR --out ZIP
    forge batch-all --count N --seed S --out DIR [--specs-dir DIR] [--jobs N] [--vertical NAME]
    forge scaffold NAME [--title STR] [--out DIR]
    forge new-vertical NAME [--title STR] [--out DIR]

退出码：0 PASS；1 FAIL；2 NOT_VERIFIED；3 STALE；4 用法或输入错误。
batch 的退出码：0 全部成功；1 有运行出错或 FAIL；2 没有 FAIL 但有 NOT_VERIFIED。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Sequence

from core import __version__
from core.contracts import ContractRegistry
from core.evidence import FAIL, NOT_VERIFIED, PASS, STALE, verify_output
from core.pipeline import InputError, build_catalog, pack_documents, run_batch, run_vertical
from verticals import load_vertical

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_NOT_VERIFIED = 2
EXIT_STALE = 3
EXIT_USAGE = 4


def _optional_path(value: str | None) -> Path | None:
    return Path(value) if value else None


def _run(args: argparse.Namespace) -> int:
    input_path = Path(args.input)
    try:
        try:
            design = json.loads(input_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InputError(f"无法读取输入 {input_path}：{exc}") from exc
        name = args.vertical or (design.get("vertical") if isinstance(design, dict) else None)
        if not isinstance(name, str) or not name:
            raise InputError("输入缺少 vertical 字段，请用 --vertical 指定")
        vertical = load_vertical(name)
        result = run_vertical(
            vertical,
            input_path,
            Path(args.out),
            rule_pack_path=_optional_path(args.rules),
            design=design,
        )
    except (InputError, LookupError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_USAGE

    evidence = result.evidence
    counts = evidence["summary"]
    print(f"运行 {result.run_id} · 垂直 {vertical.name} {vertical.version}")
    print(
        f"判定 {result.verdict}"
        f"（PASS {counts['PASS']} / FAIL {counts['FAIL']} / NOT_VERIFIED {counts['NOT_VERIFIED']} / SKIPPED {counts['SKIPPED']}）"
    )
    for check in evidence["checks"]:
        if check["status"] in (FAIL, NOT_VERIFIED):
            print(f"  [{check['status']}] {check['id']}: {check['message']}", file=sys.stderr)
    print("产物：")
    for artifact in result.artifacts:
        print(f"  {artifact.path}")
    print(f"证据：{result.evidence_path}")
    if result.package_path:
        print(f"交付包：{result.package_path}")
    else:
        print(f"未打包：{evidence['delivery']['reason']}")
    return {PASS: EXIT_OK, FAIL: EXIT_FAIL, NOT_VERIFIED: EXIT_NOT_VERIFIED}[result.verdict]


def _verify(args: argparse.Namespace) -> int:
    registry = ContractRegistry.with_core_contracts()
    report = verify_output(
        Path(args.out_dir),
        registry,
        input_path=_optional_path(args.input),
        rule_pack_path=_optional_path(args.rules),
    )
    if report.verdict is not None:
        print(f"证据判定 {report.verdict} · 时效 {report.freshness} → 状态 {report.status}")
    else:
        print(f"状态 {report.status}")
    for problem in report.problems:
        print(f"  - {problem}", file=sys.stderr)
    if report.status == PASS:
        print("证据仍然有效。")
    return {PASS: EXIT_OK, FAIL: EXIT_FAIL, NOT_VERIFIED: EXIT_NOT_VERIFIED, STALE: EXIT_STALE}.get(report.status, EXIT_USAGE)


def _batch(args: argparse.Namespace) -> int:
    try:
        result = run_batch(
            Path(args.specs_dir),
            Path(args.out),
            rule_pack_path=_optional_path(args.rules),
            vertical_name=args.vertical,
            jobs=args.jobs,
        )
    except (InputError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    for item in result.items:
        status = "ERROR" if item.error else item.verdict
        line = f"[{status}] {item.spec} → {item.out_dir}（{item.files} 个文件）"
        print(line + (f"：{item.error}" if item.error else ""))
    print(f"汇总：共 {len(result.items)} 个，成功 {len(result.items) - len(result.failures)} 个，失败 {len(result.failures)} 个")
    print(f"索引：{result.index_path}")
    return result.exit_code


def _generate(args: argparse.Namespace) -> int:
    try:
        vertical = load_vertical(args.vertical)
        generator = getattr(vertical, "generate", None)
        if generator is None:
            raise InputError(f"垂直 {args.vertical} 没有规格生成器")
        specs = generator(count=args.count, seed=args.seed)
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        categories: Counter[str] = Counter()
        for name, design in specs:
            (out_dir / name).write_text(json.dumps(design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            summarizer = getattr(vertical, "summarize", None)
            categories[summarizer(design, name)["category"] if summarizer else args.vertical] += 1
    except (InputError, LookupError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    print(f"已生成 {len(specs)} 个规格（种子 {args.seed}）→ {out_dir}")
    for category, count in categories.items():
        print(f"  {category}：{count} 个")
    return EXIT_OK


def _catalog(args: argparse.Namespace) -> int:
    try:
        result = build_catalog(Path(args.batch_dir))
    except (InputError, LookupError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    print(f"目录：共 {len(result.rows)} 个产品")
    for path in (result.csv_path, result.html_path, result.docx_path):
        print(f"  {path}")
    return EXIT_OK


def _pack_docs(args: argparse.Namespace) -> int:
    try:
        path, count = pack_documents(Path(args.batch_dir), Path(args.out))
    except (InputError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return EXIT_USAGE
    print(f"已打包 {count} 个文件：{path}")
    return EXIT_OK


def _batch_all(args: argparse.Namespace) -> int:
    """遍历 VERTICALS，每个生成 count 规格，合并后一次 run_batch + catalog。"""
    import json as _json

    from verticals import VERTICALS

    specs_dir = Path(args.specs_dir)
    specs_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for name in VERTICALS:
        if args.vertical and name != args.vertical:
            continue
        vertical = load_vertical(name)
        generator = getattr(vertical, "generate", None)
        if generator is None:
            print(f"跳过 {name}：没有规格生成器", file=sys.stderr)
            continue
        try:
            specs = generator(count=args.count, seed=args.seed)
        except Exception as exc:
            print(f"错误：{name} 生成失败：{exc}", file=sys.stderr)
            return EXIT_USAGE
        # 写规格文件；generator 已经带 vertical 字段，run_batch 能自动分派
        for fname, design in specs:
            (specs_dir / fname).write_text(_json.dumps(design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        total += len(specs)
        print(f"  {name}: {len(specs)} 规格")
    if total == 0:
        print("没有生成任何规格", file=sys.stderr)
        return EXIT_USAGE
    print(f"共生成 {total} 规格 → {specs_dir}")
    result = run_batch(
        specs_dir, Path(args.out), rule_pack_path=_optional_path(args.rules), jobs=args.jobs
    )
    print(f"批量产出：成功 {len(result.items) - len(result.failures)} / 共 {len(result.items)}")
    if not result.failures:
        build_catalog(Path(args.out))
        print(f"目录已生成：{args.out}/")
    return result.exit_code


_MINIMAL_VERTICAL_TEMPLATE = r'''"""垂直骨架：$TITLE。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.pipeline import RunContext, Stage, StageOutput, Document
from core.rules import Evaluator
from core.reporting import ReportSection

_HERE = Path(__file__).parent


class $PASCALVertical:
    name = "$NAME"
    version = "0.1.0"
    title = "$TITLE"
    input_contract = "design.$NAME@0.1.0"
    contract_directory = _HERE / "contracts"
    default_rule_pack = _HERE / "rules" / "$NAME-dfm.yaml"

    def stages(self) -> Sequence[Stage]:
        return [
            Stage("process", "工艺", "parts", self._stage_process),
            Stage("cost", "报价", "quote", self._stage_cost),
        ]

    def rule_evaluators(self) -> Mapping[str, Evaluator]:
        return {}

    def report_sections(self, ctx: RunContext) -> Sequence[ReportSection]:
        return []

    def _stage_process(self, ctx: RunContext) -> StageOutput:
        """设计 → 板件列表。"""
        design = ctx.design
        parts = []
        for p in design.get("parts", []):
            parts.append({
                "id": p["id"],
                "length": float(p["length"]),
                "width": float(p["width"]),
                "thickness": float(p.get("thickness", 18)),
            })
        artifact = ctx.write_artifact(
            "cutlist.csv", "cutlist", "text/csv",
            "id,length,width,thickness\n" + "\n".join(f"{pt['id']},{pt['length']},{pt['width']},{pt['thickness']}" for pt in parts) + "\n"
        )
        return StageOutput(data=parts, artifacts=[artifact])

    def _stage_cost(self, ctx: RunContext) -> StageOutput:
        parts, = ctx.require("parts")
        design = ctx.design
        unit_price = float(design.get("unit_price", 0))
        total_parts = len(parts)
        total_area = sum(p["length"] * p["width"] * p["thickness"] / 1e6 for p in parts)
        quote = {
            "currency": "CNY",
            "unit_price": unit_price,
            "parts": [dict(p) for p in parts],
            "totals": {
                "part_count": total_parts,
                "volume_m3": round(total_area, 4),
                "material_cost": round(total_area * unit_price, 2),
                "total": round(total_area * unit_price, 2),
            },
        }
        artifact = ctx.write_artifact("quote.json", "quote", "application/json", json.dumps(quote, ensure_ascii=False, indent=2) + "\n")
        artifact_md = ctx.write_artifact(
            "quote.md", "quote", "text/markdown",
            f"# {design.get('project', {}).get('name', '$TITLE')} 报价\n\n共 {total_parts} 件，总价 {quote['totals']['total']} CNY。\n"
        )
        return StageOutput(data=quote, artifacts=[artifact, artifact_md])

    def generate(self, count: int, seed: int) -> list[tuple[str, dict[str, Any]]]:
        import random
        rng = random.Random(f"product-forge/{seed}/{self.name}")
        specs: list[tuple[str, dict[str, Any]]] = []
        for i in range(1, count + 1):
            parts = []
            n_parts = rng.randint(1, 4)
            for j in range(n_parts):
                parts.append({
                    "id": f"P{j+1}",
                    "length": rng.randint(200, 2000),
                    "width": rng.randint(100, 800),
                    "thickness": rng.choice([12, 18, 25]),
                })
            design = {
                "contract": self.input_contract,
                "vertical": self.name,
                "project": {"name": f"{self.title} {i:03d}"},
                "unit_price": rng.choice([180, 220, 260]),
                "parts": parts,
            }
            specs.append((f"part-{i:03d}.json", design))
        return specs

    def summarize(self, design: Mapping[str, Any], name: str) -> Mapping[str, str]:
        parts = design.get("parts", [])
        return {
            "category": self.title,
            "size": f"{len(parts)}件",
        }


def get_vertical() -> "$PASCALVertical":
    return $PASCALVertical()
'''


def _render(parts_template: str, *, name: str, pascal: str, title: str) -> str:
    """用字符串替换渲染模板，完全避开 format 的大括号转义。"""
    return (parts_template
        .replace("$NAME", name)
        .replace("$PASCAL", pascal)
        .replace("$TITLE", title))


def _scaffold(args: argparse.Namespace) -> int:
    """生成新垂直的最小骨架：14 模块 + 4 契约 + 规则包 + 样例 + 测试。"""
    import re

    name = args.name
    if not re.match(r"^[a-z][a-z0-9_]*$", name):
        print(f"错误：垂直名必须是小写字母开头的标识符，got {name!r}", file=sys.stderr)
        return EXIT_USAGE
    pascal = "".join(part.capitalize() for part in name.split("_"))
    title = args.title or name.replace("_", " ").title()

    from verticals import VERTICALS

    if name in VERTICALS:
        print(f"错误：垂直 {name!r} 已存在", file=sys.stderr)
        return EXIT_USAGE

    root = Path(args.out) / name
    root.mkdir(parents=True, exist_ok=True)

    # 写 vertical.py（核心模块）
    (root / "vertical.py").write_text(_render(_MINIMAL_VERTICAL_TEMPLATE, name=name, pascal=pascal, title=title), encoding="utf-8")

    # 写 __init__.py
    (root / "__init__.py").write_text(f'"""垂直骨架：{title}。"""\nfrom .vertical import get_vertical\n__all__ = ["get_vertical"]\n', encoding="utf-8")

    # 占位模块（空 stub，让 imports 安全）
    for mod in ("checks", "costing", "document", "dxf", "generator", "images", "model", "nesting", "process", "report", "rules", "artifacts"):
        content = '"""该模块由核心流水线按需调用；当前骨架留空占位。"""\nfrom __future__ import annotations\n'
        (root / f"{mod}.py").write_text(content, encoding="utf-8")

    # contracts 目录：4 个契约（最小 JSON Schema）
    contracts_dir = root / "contracts"
    contracts_dir.mkdir(parents=True, exist_ok=True)
    schemas = {
        f"design.{name}": {
            "contract": f"design.{name}@0.1.0",
            "vertical": name,
            "required": ["contract", "vertical", "project", "parts"],
            "properties": {
                "contract": {"const": f"design.{name}@0.1.0"},
                "vertical": {"const": name},
                "project": {"type": "object"},
                "parts": {"type": "array"},
                "unit_price": {"type": "number"},
            },
        },
        f"cutlist.{name}": {
            "contract": f"cutlist.{name}@0.1.0",
            "vertical": name,
            "properties": {"parts": {"type": "array"}},
        },
        f"nesting.{name}": {
            "contract": f"nesting.{name}@0.1.0",
            "vertical": name,
            "properties": {"sheets": {"type": "array"}},
        },
        f"quote.{name}": {
            "contract": f"quote.{name}@0.1.0",
            "vertical": name,
            "properties": {"totals": {"type": "object"}},
        },
    }
    for key, schema in schemas.items():
        (contracts_dir / f"{key}").mkdir(exist_ok=True)
        (contracts_dir / f"{key}" / "0.1.0.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # rules 目录：一个最小 DFM 规则包（符合 rulepack@1.0.0 契约）
    rules_dir = root / "rules"
    rules_dir.mkdir(parents=True, exist_ok=True)
    rule_id = name.replace("_", "-") + "-dfm"
    rule_yaml = f"""contract: rulepack@1.0.0
id: {rule_id}
version: 0.1.0
vertical: {name}
title: {title} DFM 规则（骨架默认）
description: 骨架默认 DFM 规则。默认全部 disabled，开发时按需启用并实现对应评估器。
rules:
  - id: COST_POSITIVE
    title: 报价总额必须为正
    severity: error
    enabled: false
    threshold: 0
    applies_to: quote
    explain: 报价总额必须大于 0。
  - id: PARTS_NOT_EMPTY
    title: 至少有一个板件
    severity: error
    enabled: false
    threshold: 0
    applies_to: parts
    explain: 必须至少有一个板件。
"""
    (rules_dir / f"{name}-dfm.yaml").write_text(rule_yaml, encoding="utf-8")

    # samples 目录：一个示例 JSON
    samples_dir = root / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)
    sample_design = {
        "contract": f"design.{name}@0.1.0",
        "vertical": name,
        "project": {"name": f"{title} 样例"},
        "unit_price": 200,
        "parts": [
            {"id": "P1", "length": 600, "width": 400, "thickness": 18},
            {"id": "P2", "length": 600, "width": 300, "thickness": 18},
        ],
    }
    (samples_dir / "demo.json").write_text(json.dumps(sample_design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # tests：写一个 smoke test
    tests_dir = root.parent.parent / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    test_file = tests_dir / f"test_{name}.py"
    test_content = f'''"""骨架测试：{title} 流水线能 PASS 并写出全部产物。"""
from __future__ import annotations

import subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def test_{name}_sample_passes(tmp_path):
    """示例设计能通过整个流水线。"""
    vertical = REPO / "verticals" / "{name}"
    sample = vertical / "samples" / "demo.json"
    assert sample.is_file(), f"缺少 {{sample}}"
    out = tmp_path / "out"
    env = dict(**__import__("os").environ, PYTHONPATH=str(REPO))
    result = subprocess.run(
        [sys.executable, str(REPO / "core" / "cli.py"), "run", str(sample), "-o", str(out)],
        capture_output=True, text=True, env=env, cwd=str(REPO),
    )
    assert result.returncode == 0, f"{{result.stdout}}\\n{{result.stderr}}"
    assert (out / "quote.json").is_file()
    assert (out / "quote.md").is_file()
    assert (out / "cutlist.csv").is_file()
    assert (out / "evidence.json").is_file()


def test_{name}_generator_produces_specs():
    """生成器能返回规格列表。"""
    import importlib
    mod = importlib.import_module("verticals.{name}")
    v = mod.get_vertical()
    specs = v.generate(3, seed=42)
    assert len(specs) == 3
    for fname, design in specs:
        assert fname.endswith(".json")
        assert design["vertical"] == "{name}"
'''
    # 不覆盖已有的测试文件
    if not test_file.is_file():
        test_file.write_text(test_content, encoding="utf-8")

    # 打印生成摘要
    print(f"骨架已生成 → {root}")
    for path in sorted(root.rglob("*")):
        if path.is_file():
            print(f"  {path.relative_to(root)}")
    print(f"样例：{samples_dir / 'demo.json'}")
    print(f"测试：{test_file}")
    print("\n接下来：")
    print(f"  1. 在 verticals/__init__.py 的 VERTICALS 元组里加上 '{name}'")
    print(f"  2. 在 pyproject.toml 的 setuptools packages 和 package-data 里加上 verticals.{name}")
    print(f"  3. 运行 PYTHONPATH=. .venv/bin/python -m forge run verticals/{name}/samples/demo.json -o /tmp/{name} --vertical {name}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forge", description="product-forge：AI 产物 → 可验证、可交付产品")
    parser.add_argument("--version", action="version", version=f"product-forge {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="运行垂直流水线，从输入生成全部产物、证据与交付包")
    run_parser.add_argument("input", help="设计 JSON")
    run_parser.add_argument("-o", "--out", required=True, help="输出目录")
    run_parser.add_argument("--rules", help="规则包（.yaml/.json），缺省用垂直自带规则包")
    run_parser.add_argument("--vertical", help="垂直名，缺省取输入的 vertical 字段")
    run_parser.set_defaults(handler=_run)

    verify_parser = sub.add_parser("verify", help="复核输出目录中的证据是否仍然有效")
    verify_parser.add_argument("out_dir", help="forge run 的输出目录")
    verify_parser.add_argument("--input", help="输入文件，缺省按证据记录的路径")
    verify_parser.add_argument("--rules", help="规则包，缺省按证据记录的路径")
    verify_parser.set_defaults(handler=_verify)

    batch_parser = sub.add_parser("batch", help="批量处理目录下的全部 JSON 规格，每个产品一个子目录，并生成汇总索引")
    batch_parser.add_argument("specs_dir", help="规格目录（处理其中全部 *.json）")
    batch_parser.add_argument("-o", "--out", required=True, help="输出目录")
    batch_parser.add_argument("--rules", help="规则包（.yaml/.json），缺省用垂直自带规则包")
    batch_parser.add_argument("--vertical", help="垂直名，缺省取各输入的 vertical 字段")
    batch_parser.add_argument("--jobs", type=int, default=1, help="并行进程数，缺省 1（串行）；结果与串行一致")
    batch_parser.set_defaults(handler=_batch)

    generate_parser = sub.add_parser("generate", help="按品类生成可通过规则校验的规格 JSON（同一个种子逐字节可复现）")
    generate_parser.add_argument("--count", type=int, required=True, help="规格数量")
    generate_parser.add_argument("--seed", type=int, required=True, help="随机种子")
    generate_parser.add_argument("-o", "--out", required=True, help="输出目录")
    generate_parser.add_argument("--vertical", default="furniture", help="垂直名，缺省 furniture")
    generate_parser.set_defaults(handler=_generate)

    catalog_parser = sub.add_parser("catalog", help="为批量产出生成总目录 catalog.csv / catalog.html / catalog.docx")
    catalog_parser.add_argument("batch_dir", help="forge batch 的输出目录")
    catalog_parser.set_defaults(handler=_catalog)

    pack_parser = sub.add_parser("pack-docs", help="把各产品的 product.docx 与总目录打成一个 zip")
    pack_parser.add_argument("batch_dir", help="forge batch 的输出目录（已运行 forge catalog）")
    pack_parser.add_argument("-o", "--out", required=True, help="输出的 zip 路径")
    pack_parser.set_defaults(handler=_pack_docs)

    batch_all_parser = sub.add_parser("batch-all", help="遍历所有垂直分别生成规格，一次批量运行并生成目录")
    batch_all_parser.add_argument("--count", type=int, required=True, help="每个垂直的规格数量")
    batch_all_parser.add_argument("--seed", type=int, required=True, help="随机种子（逐字节可复现）")
    batch_all_parser.add_argument("-o", "--out", required=True, help="输出目录")
    batch_all_parser.add_argument("--specs-dir", required=True, help="规格缓存目录（写入各垂直的 JSON）")
    batch_all_parser.add_argument("--rules", help="规则包（.yaml/.json），缺省用各垂直自带规则包")
    batch_all_parser.add_argument("--jobs", type=int, default=1, help="并行进程数，缺省 1（串行）；结果与串行一致")
    batch_all_parser.add_argument("--vertical", help="只跑指定垂直，缺省全部")
    batch_all_parser.set_defaults(handler=_batch_all)

    scaffold_parser = sub.add_parser("scaffold", help="生成新垂直的最小可运行骨架（模块+契约+规则+样例+测试）")
    scaffold_parser.add_argument("name", help="垂直名（小写下划线标识符，如 cool_machines）")
    scaffold_parser.add_argument("--title", help="中文标题，缺省自动生成")
    scaffold_parser.add_argument("-o", "--out", default="verticals", help="垂直目录根，缺省 verticals/")
    scaffold_parser.set_defaults(handler=_scaffold)

    # new-vertical 是 scaffold 的别名
    scaffold2 = sub.add_parser("new-vertical", help="scaffold 的别名")
    scaffold2.add_argument("name", help="垂直名")
    scaffold2.add_argument("--title", help="中文标题")
    scaffold2.add_argument("-o", "--out", default="verticals", help="垂直目录根")
    scaffold2.set_defaults(handler=_scaffold)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
