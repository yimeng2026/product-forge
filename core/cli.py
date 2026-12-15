"""命令行入口。

    forge run INPUT --out DIR [--rules PACK] [--vertical NAME]
    forge verify OUT_DIR [--input PATH] [--rules PACK]
    forge batch SPECS_DIR --out DIR [--rules PACK] [--vertical NAME] [--jobs N]
    forge generate --count N --seed S --out DIR [--vertical NAME]
    forge catalog BATCH_DIR
    forge pack-docs BATCH_DIR --out ZIP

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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
