"""自包含的 HTML 报告：内联 CSS 与 SVG，不依赖任何外部资源。"""

from __future__ import annotations

import html as _html
import json
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; padding: 24px; font: 14px/1.55 -apple-system, "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif; color: #1f2937; background: #f3f4f6; }
main { max-width: 1280px; margin: 0 auto; }
section { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px 20px; margin-bottom: 16px; overflow-x: auto; }
h1 { font-size: 20px; margin: 0 0 8px; }
h2 { font-size: 16px; margin: 0 0 12px; }
dl.meta { display: grid; grid-template-columns: max-content 1fr; gap: 4px 16px; margin: 12px 0 0; }
dl.meta dt { color: #6b7280; }
dl.meta dd { margin: 0; word-break: break-all; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td { border: 1px solid #e5e7eb; padding: 5px 8px; text-align: left; vertical-align: top; }
th { background: #f9fafb; white-space: nowrap; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.badge { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.status-pass { background: #dcfce7; color: #166534; }
.status-fail { background: #fee2e2; color: #991b1b; }
.status-not_verified { background: #fef3c7; color: #92400e; }
.status-skipped { background: #e5e7eb; color: #374151; }
.status-stale { background: #ede9fe; color: #5b21b6; }
.status-packaged { background: #dcfce7; color: #166534; }
.status-blocked { background: #fee2e2; color: #991b1b; }
.sev-error { color: #991b1b; font-weight: 600; }
.sev-warning { color: #92400e; }
.sev-info { color: #374151; }
.note { color: #6b7280; margin: 8px 0 0; }
table.checks td:nth-child(5) { max-width: 360px; }
table.checks td:nth-child(n+6) { max-width: 240px; word-break: break-all; }
table.checks .note { margin: 4px 0 0; font-size: 12px; }
h3 { font-size: 14px; margin: 16px 0 8px; }
svg { max-width: 100%; height: auto; }
@media print { body { background: #fff; padding: 0; } section { break-inside: avoid; } }
"""


class RawHTML(str):
    """已转义、可直接嵌入报告的 HTML 片段。"""


def escape(value: Any) -> str:
    return _html.escape(str(value), quote=True)


def compact(value: Any, limit: int = 200) -> str:
    """把实测值/阈值压成一行 JSON；过长时截断。"""
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return text if len(text) <= limit else text[: limit - 1] + "…"


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]], *, cls: str = "") -> str:
    head = "".join(f"<th>{escape(header)}</th>" for header in headers)
    body = []
    for row in rows:
        cells = "".join(f"<td>{cell if isinstance(cell, RawHTML) else escape(cell)}</td>" for cell in row)
        body.append(f"<tr>{cells}</tr>")
    return f'<table class="{escape(cls)}"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def badge(status: str) -> RawHTML:
    return RawHTML(f'<span class="badge status-{escape(status.lower())}">{escape(status)}</span>')


@dataclass(frozen=True)
class ReportSection:
    id: str
    title: str
    html: str


def _meta(evidence: Mapping[str, Any]) -> str:
    code = evidence["code"]
    commit = code.get("commit")
    commit_text = f"{commit[:12]}（工作树有未提交改动）" if commit and code.get("dirty") else (commit[:12] if commit else "不在 git 仓库中")
    rule_pack = evidence["rule_pack"]
    delivery = evidence["delivery"]
    rows = [
        ("运行", f"{evidence['run_id']} · {evidence['created_at']}"),
        ("垂直", f"{evidence['vertical']['name']} {evidence['vertical']['version']}"),
        ("工具", f"{evidence['tool']['name']} {evidence['tool']['version']}"),
        ("输入", f"{evidence['input']['path']} · sha256 {evidence['input']['sha256']}"),
        ("规则包", f"{rule_pack['id']}@{rule_pack['version']} · sha256 {rule_pack['sha256']} · 启用 {rule_pack['enabled']} / 停用 {rule_pack['disabled']}"),
        ("代码", f"commit {commit_text} · 源码指纹 {code['source_sha256']}"),
        ("交付", f"{delivery['status']}" + (f" · {delivery['reason']}" if delivery.get("reason") else "")),
    ]
    items = "".join(f"<dt>{escape(key)}</dt><dd>{escape(value)}</dd>" for key, value in rows)
    return f'<dl class="meta">{items}</dl>'


def _checks_table(evidence: Mapping[str, Any]) -> str:
    rows = []
    for check in evidence["checks"]:
        message = escape(check["message"])
        if check.get("explain"):
            message += f'<div class="note">{escape(check["explain"])}</div>'
        rows.append(
            [
                check["id"],
                check["kind"],
                badge(check["status"]),
                RawHTML(f'<span class="sev-{escape(check["severity"])}">{escape(check["severity"])}</span>'),
                RawHTML(message),
                compact(check.get("measured")),
                compact(check.get("threshold")),
            ]
        )
    return table(["检查项", "类型", "状态", "严重度", "结论与解释", "实测", "阈值"], rows, cls="checks")


def _artifacts_table(evidence: Mapping[str, Any]) -> str:
    rows = [
        [item["name"], item["role"], item["media_type"], item["bytes"], item["sha256"]]
        for item in evidence["artifacts"]
    ]
    # 证据、交付清单与交付包都在本报告写出之后才生成（它们要记录本报告的摘要），这里只能列文件名
    delivery = evidence["delivery"]
    rows.append(["evidence.json", "evidence", "application/json", "—", "本报告写出后生成"])
    later = (("manifest.json", "manifest", "application/json"), ("delivery.zip", "package", "application/zip"))
    for name, role, media_type in later:
        if delivery["status"] == "PACKAGED":
            rows.append([name, role, media_type, "—", "本报告写出后生成"])
        else:
            rows.append([name, role, media_type, "—", f"未生成：{delivery['reason']}"])
    note = '<p class="note">本报告自身的摘要记录在 evidence.json 中；判定 PASS 时，evidence.json 的摘要记录在 manifest.json 中。</p>'
    return table(["文件", "角色", "类型", "字节", "sha256"], rows) + note


def page(title: str, body: str) -> str:
    """带平台样式的独立 HTML 页面（自包含，无外部资源）。"""
    return (
        "<!doctype html>\n"
        '<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_CSS}</style></head>"
        f"<body><main>{body}</main></body></html>\n"
    )


def render_report(*, title: str, evidence: Mapping[str, Any], sections: Sequence[ReportSection]) -> str:
    status = "STALE" if evidence.get("freshness") != "FRESH" else evidence["verdict"]
    summary = evidence["summary"]
    summary_text = " · ".join(f"{key} {value}" for key, value in summary.items())
    blocks = [
        "<section>",
        f"<h1>{escape(title)} {badge(status)}</h1>",
        f'<p class="note">检查项合计：{escape(summary_text)}</p>',
        _meta(evidence),
        "</section>",
    ]
    for section in sections:
        blocks.append(f'<section id="{escape(section.id)}"><h2>{escape(section.title)}</h2>{section.html}</section>')
    blocks.append(f'<section id="evidence"><h2>证据明细</h2>{_checks_table(evidence)}</section>')
    blocks.append(f'<section id="artifacts"><h2>产物清单</h2>{_artifacts_table(evidence)}</section>')
    return page(title, "".join(blocks))
