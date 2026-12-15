"""批量运行：逐个处理规格文件，单个失败不阻塞其他，最后生成汇总索引。

jobs > 1 时用进程池并行。每个产品的输出只取决于它的输入，汇总按规格文件名排序，
所以并行不改变结果。
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.evidence import FAIL, NOT_VERIFIED, PASS
from core.paths import display_path
from core.reporting import RawHTML, badge, escape, page, table
from verticals import load_vertical

from .runner import InputError, run_vertical


@dataclass
class BatchItem:
    spec: str
    out_dir: str
    name: str | None = None  # 项目名；运行出错时为空
    verdict: str | None = None  # PASS / FAIL / NOT_VERIFIED；运行出错时为空
    packaged: bool = False
    files: int = 0
    error: str | None = None
    quote_total: float | None = None
    currency: str | None = None
    category: str | None = None  # 垂直提供 summarize 时才有
    size: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.verdict == PASS and self.packaged


@dataclass
class BatchResult:
    out_dir: Path
    specs_dir: str
    generated_at: str
    items: list[BatchItem]
    index_path: Path
    html_path: Path

    @property
    def failures(self) -> list[BatchItem]:
        return [item for item in self.items if not item.ok]

    @property
    def exit_code(self) -> int:
        """0 全部成功；1 有运行出错或判定 FAIL；2 没有 FAIL 但有 NOT_VERIFIED。"""
        if any(item.error is not None or item.verdict == FAIL for item in self.items):
            return 1
        return 2 if any(item.verdict == NOT_VERIFIED for item in self.items) else 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "specs_dir": self.specs_dir,
            "total": len(self.items),
            "succeeded": len(self.items) - len(self.failures),
            "failed": len(self.failures),
            "products": [asdict(item) for item in self.items],
        }


def _run_one(spec: Path, product_dir: Path, rule_pack_path: Path | None, vertical_name: str | None) -> BatchItem:
    item = BatchItem(spec=display_path(spec), out_dir=display_path(product_dir))
    try:
        design = json.loads(spec.read_text(encoding="utf-8"))
        name = vertical_name or (design.get("vertical") if isinstance(design, dict) else None)
        if not isinstance(name, str) or not name:
            raise InputError("输入缺少 vertical 字段")
        result = run_vertical(
            load_vertical(name), spec, product_dir, rule_pack_path=rule_pack_path, design=design
        )
    except Exception as exc:  # 单个规格失败不影响其他规格
        item.error = f"{type(exc).__name__}: {exc}"
        return item
    item.name = design["project"]["name"]
    summarizer = getattr(load_vertical(name), "summarize", None)
    if summarizer is not None:
        summary = summarizer(design, spec.name)
        item.category, item.size = summary.get("category"), summary.get("size")
    item.verdict = result.verdict
    item.packaged = result.packaged
    quote_path = product_dir / "quote.json"
    if quote_path.is_file():
        quote = json.loads(quote_path.read_text(encoding="utf-8"))
        totals = quote.get("totals")
        item.quote_total = totals["total"] if isinstance(totals, dict) and "total" in totals else quote.get("total")
        item.currency = quote["currency"]
    item.files = sum(1 for path in product_dir.iterdir() if path.is_file())
    return item


def _index_html(result: BatchResult) -> str:
    rows = []
    for item in result.items:
        status = RawHTML('<span class="badge status-fail">ERROR</span>') if item.error else badge(item.verdict or "")
        base = Path(item.out_dir).name  # 索引与各产品目录同级，链接用目录名
        links = []
        if item.verdict is not None:
            links.append(f'<a href="{escape(base)}/report.html">报告</a>')
            if (result.out_dir / base / "product.docx").is_file():
                links.append(f'<a href="{escape(base)}/product.docx">Word</a>')
            if item.packaged:
                links.append(f'<a href="{escape(base)}/delivery.zip">交付包</a>')
        quote = "—" if item.quote_total is None else f"{item.quote_total:,.2f} {item.currency}"
        rows.append(
            [
                item.spec,
                item.category or "—",
                item.name or "—",
                item.size or "—",
                status,
                item.files,
                quote,
                RawHTML(" · ".join(links)) or "—",
                item.error or "",
            ]
        )
    summary = f"共 {len(result.items)} 个规格，成功 {len(result.items) - len(result.failures)} 个，失败 {len(result.failures)} 个 · {result.generated_at}"
    body = (
        f"<section><h1>批量产出索引 {badge('PASS' if not result.failures else 'FAIL')}</h1>"
        f'<p class="note">{escape(summary)}</p>'
        + table(["规格", "品类", "产品", "尺寸 mm", "判定", "文件数", "报价", "入口", "错误"], rows)
        + "</section>"
    )
    return page("批量产出索引", body)


def run_batch(
    specs_dir: Path,
    out_dir: Path,
    *,
    rule_pack_path: Path | None = None,
    vertical_name: str | None = None,
    jobs: int = 1,
) -> BatchResult:
    """处理 specs_dir 下全部 JSON 规格，每个产品一个子目录，并写出 index.json / index.html。"""
    specs = sorted(specs_dir.glob("*.json"))
    if not specs:
        raise InputError(f"{specs_dir} 下没有 JSON 规格文件")
    if jobs < 1:
        raise InputError("并行数必须为正整数")
    out_dir.mkdir(parents=True, exist_ok=True)
    product_dirs = [out_dir / spec.stem for spec in specs]
    if jobs > 1 and len(specs) > 1:
        count = len(specs)
        with ProcessPoolExecutor(max_workers=min(jobs, count)) as executor:
            items = list(
                executor.map(_run_one, specs, product_dirs, [rule_pack_path] * count, [vertical_name] * count)
            )
    else:
        items = [_run_one(spec, product_dir, rule_pack_path, vertical_name) for spec, product_dir in zip(specs, product_dirs)]
    result = BatchResult(
        out_dir=out_dir,
        specs_dir=display_path(specs_dir),
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        items=items,
        index_path=out_dir / "index.json",
        html_path=out_dir / "index.html",
    )
    result.index_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result.html_path.write_text(_index_html(result), encoding="utf-8")
    return result
