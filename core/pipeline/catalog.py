"""批量产出的总目录与文档打包。

目录读批量索引 index.json，逐个产品取回规格，交给垂直的 summarize / thumbnail
（都是可选接口）得到品类、尺寸和缩略图，写出 catalog.csv、catalog.html、catalog.docx。
pack_documents 再把各产品的 product.docx 与目录打成一个 zip。
"""

from __future__ import annotations

import base64
import csv
import io
import json
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.paths import resolve_path
from core.reporting import RawHTML, badge, escape, page, table
from verticals import load_vertical

from .runner import InputError

CATALOG_CSV = "catalog.csv"
CATALOG_HTML = "catalog.html"
CATALOG_DOCX = "catalog.docx"
DOCUMENT_NAME = "product.docx"
CSV_COLUMNS = ("序号", "规格", "品类", "产品", "尺寸_mm", "判定", "文件数", "报价", "币种", "目录", "Word")
PRODUCT_WIDTHS_CM = (1.1, 3.8, 2.0, 4.0, 3.8, 2.9, 1.5, 1.8, 4.8)
PRODUCT_HEADERS = ("序号", "缩略图", "品类", "产品", "尺寸 mm", "报价", "文件数", "判定", "目录")
PLACEHOLDER = "—"


@dataclass(frozen=True)
class CatalogRow:
    number: int
    spec: str
    product: str
    category: str
    size: str
    verdict: str
    files: int
    quote_total: float | None
    currency: str | None
    directory: str
    document: bool
    thumbnail: bytes | None


@dataclass(frozen=True)
class CatalogResult:
    rows: list[CatalogRow]
    csv_path: Path
    html_path: Path
    docx_path: Path


def _load_index(batch_dir: Path) -> Mapping[str, Any]:
    index_path = batch_dir / "index.json"
    if not index_path.is_file():
        raise InputError(f"{batch_dir} 下没有 index.json，请先运行 forge batch")
    try:
        return json.loads(index_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputError(f"{index_path} 不是合法的 JSON：{exc}") from exc


def _describe(product: Mapping[str, Any]) -> tuple[str, str, bytes | None]:
    """返回（品类, 尺寸, 缩略图 PNG）。取不到规格或垂直不支持时用占位值。"""
    if not product.get("verdict"):
        return PLACEHOLDER, PLACEHOLDER, None
    path = resolve_path(product["spec"])
    if path is None:
        return PLACEHOLDER, PLACEHOLDER, None
    try:
        design = json.loads(path.read_text(encoding="utf-8"))
        vertical = load_vertical(design["vertical"])
    except (OSError, KeyError, TypeError, LookupError, json.JSONDecodeError):
        return PLACEHOLDER, PLACEHOLDER, None
    summary = vertical.summarize(design, path.name) if hasattr(vertical, "summarize") else {}
    thumbnail = vertical.thumbnail(design) if hasattr(vertical, "thumbnail") else None
    return summary.get("category", PLACEHOLDER), summary.get("size", PLACEHOLDER), thumbnail


def _money(row: CatalogRow) -> str:
    return PLACEHOLDER if row.quote_total is None else f"{row.quote_total:,.2f} {row.currency or ''}".strip()


def _summary(rows: Sequence[CatalogRow], generated_at: str) -> str:
    quotes = [row.quote_total for row in rows if row.quote_total is not None]
    categories = {row.category for row in rows}
    total = f"，报价合计 {sum(quotes):,.2f} {rows[0].currency or ''}".rstrip() if quotes else ""
    return f"共 {len(rows)} 个产品，{len(categories)} 个品类{total} · {generated_at}"


def _csv(rows: Sequence[CatalogRow]) -> str:
    """带 BOM 的 UTF-8，Excel 直接打开不乱码。"""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow(
            [
                row.number,
                row.spec,
                row.category,
                row.product,
                row.size,
                row.verdict,
                row.files,
                "" if row.quote_total is None else f"{row.quote_total:.2f}",
                row.currency or "",
                row.directory,
                "有" if row.document else "无",
            ]
        )
    return "\ufeff" + buffer.getvalue()


def _thumbnail_html(row: CatalogRow) -> RawHTML:
    if row.thumbnail is None:
        return RawHTML(PLACEHOLDER)
    data = base64.b64encode(row.thumbnail).decode("ascii")
    return RawHTML(
        f'<img src="data:image/png;base64,{data}" alt="{escape(row.product)} 示意图" '
        'style="max-width:120px;height:auto;display:block">'
    )


def _links_html(row: CatalogRow) -> RawHTML:
    if row.verdict == "ERROR":
        return RawHTML(PLACEHOLDER)
    links = [f'<a href="{escape(row.directory)}/report.html">报告</a>']
    if row.document:
        links.append(f'<a href="{escape(row.directory)}/{DOCUMENT_NAME}">Word</a>')
    return RawHTML(" · ".join(links))


def _html(rows: Sequence[CatalogRow], generated_at: str) -> str:
    body_rows = [
        [
            row.number,
            _thumbnail_html(row),
            row.category,
            row.product,
            row.size,
            _money(row),
            row.files,
            badge(row.verdict),
            _links_html(row),
        ]
        for row in rows
    ]
    ok = all(row.verdict == "PASS" for row in rows)
    body = (
        f"<section><h1>产品总目录 {badge('PASS' if ok else 'FAIL')}</h1>"
        f'<p class="note">{escape(_summary(rows, generated_at))}</p>'
        '<p class="note">缩略图为柜体正视图示意图，非渲染效果图。</p>'
        + table(["序号", "缩略图", "品类", "产品", "尺寸 mm", "报价", "文件数", "判定", "入口"], body_rows)
        + "</section>"
    )
    return page("产品总目录", body)


class _Word:
    """A4 横向的 Word 文档：标题、段落、表格（单元格可以是 PNG 缩略图）。"""

    _BODY_FONT = ("Arial", "宋体")
    _HEADING_FONT = ("Arial", "微软雅黑")
    _INK = (17, 24, 39)
    _GRAY = (107, 114, 128)

    def __init__(self) -> None:
        from docx import Document as Word
        from docx.oxml.ns import qn
        from docx.shared import Cm

        self._qn = qn
        self._doc = Word()
        section = self._doc.sections[0]
        section.page_width, section.page_height = Cm(29.7), Cm(21.0)
        for name in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(section, name, Cm(1.5))
        self._font(self._doc.styles["Normal"], self._BODY_FONT, 9)
        self._font(self._doc.styles["Heading 1"], self._HEADING_FONT, 16, bold=True, color=self._INK)
        self._font(self._doc.styles["Heading 2"], self._HEADING_FONT, 12, bold=True, color=self._INK)

    def _font(self, target: Any, fonts: tuple[str, str], size: float, *, bold: bool = False, color: tuple[int, int, int] | None = None) -> None:
        from docx.shared import Pt, RGBColor

        target.font.name = fonts[0]
        target.font.size = Pt(size)
        target.font.bold = bold
        if color is not None:
            target.font.color.rgb = RGBColor(*color)
        target._element.get_or_add_rPr().get_or_add_rFonts().set(self._qn("w:eastAsia"), fonts[1])

    def heading(self, text: str, level: int = 1) -> None:
        self._doc.add_heading(text, level=level)

    def para(self, text: str, *, color: tuple[int, int, int] | None = None) -> None:
        paragraph = self._doc.add_paragraph()
        self._font(paragraph.add_run(text), self._BODY_FONT, 9, color=color)

    def table(self, headers: Sequence[str], rows: Sequence[Sequence[Any]], *, widths_cm: Sequence[float]) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm

        table = self._doc.add_table(rows=1, cols=len(headers), style="Table Grid")
        table.autofit = False
        for column, width in zip(table.columns, widths_cm):
            column.width = Cm(width)  # 写入 tblGrid，LibreOffice 按它排版
        for cell, header, width in zip(table.rows[0].cells, headers, widths_cm):
            cell.width = Cm(width)
            cell.text = header
            for run in cell.paragraphs[0].runs:
                self._font(run, self._BODY_FONT, 8.5, bold=True)
        for row in rows:
            cells = table.add_row().cells
            for cell, value, width in zip(cells, row, widths_cm):
                cell.width = Cm(width)
                if isinstance(value, (bytes, bytearray)):
                    cell.text = ""
                    cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cell.paragraphs[0].add_run().add_picture(io.BytesIO(value), width=Cm(width - 0.4))
                else:
                    cell.text = "" if value is None else str(value)
                    for run in cell.paragraphs[0].runs:
                        self._font(run, self._BODY_FONT, 8.5)

    def save(self) -> bytes:
        buffer = io.BytesIO()
        self._doc.save(buffer)
        return buffer.getvalue()


def _docx(rows: Sequence[CatalogRow], generated_at: str) -> bytes:
    doc = _Word()
    doc.heading("产品总目录")
    doc.para(_summary(rows, generated_at))
    doc.para("缩略图为柜体正视图示意图，非渲染效果图。", color=_Word._GRAY)

    doc.heading("品类汇总", level=2)
    summary_rows = []
    for category in dict.fromkeys(row.category for row in rows):
        quotes = [row.quote_total for row in rows if row.category == category and row.quote_total is not None]
        summary_rows.append(
            [
                category,
                sum(1 for row in rows if row.category == category),
                f"{sum(quotes):,.2f}" if quotes else PLACEHOLDER,
                f"{min(quotes):,.2f}" if quotes else PLACEHOLDER,
                f"{max(quotes):,.2f}" if quotes else PLACEHOLDER,
            ]
        )
    doc.table(["品类", "数量", "报价合计", "最低报价", "最高报价"], summary_rows, widths_cm=(4.0, 2.5, 4.0, 4.0, 4.0))

    doc.heading("产品清单", level=2)
    product_rows = [
        [
            row.number,
            row.thumbnail if row.thumbnail is not None else PLACEHOLDER,
            row.category,
            row.product,
            row.size,
            _money(row),
            row.files,
            row.verdict,
            row.directory,
        ]
        for row in rows
    ]
    doc.table(PRODUCT_HEADERS, product_rows, widths_cm=PRODUCT_WIDTHS_CM)
    return doc.save()


def build_catalog(batch_dir: Path) -> CatalogResult:
    """读 batch_dir/index.json，写出 catalog.csv、catalog.html、catalog.docx。"""
    index = _load_index(batch_dir)
    rows: list[CatalogRow] = []
    for number, product in enumerate(index["products"], 1):
        category, size, thumbnail = _describe(product)
        directory = Path(product["out_dir"]).name
        rows.append(
            CatalogRow(
                number=number,
                spec=Path(product["spec"]).name,
                product=product.get("name") or PLACEHOLDER,
                category=category,
                size=size,
                verdict=product.get("verdict") or "ERROR",
                files=product.get("files", 0),
                quote_total=product.get("quote_total"),
                currency=product.get("currency"),
                directory=directory,
                document=(batch_dir / directory / DOCUMENT_NAME).is_file(),
                thumbnail=thumbnail,
            )
        )
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = CatalogResult(
        rows=rows,
        csv_path=batch_dir / CATALOG_CSV,
        html_path=batch_dir / CATALOG_HTML,
        docx_path=batch_dir / CATALOG_DOCX,
    )
    result.csv_path.write_text(_csv(rows), encoding="utf-8")
    result.html_path.write_text(_html(rows, generated_at), encoding="utf-8")
    result.docx_path.write_bytes(_docx(rows, generated_at))
    return result


def pack_documents(batch_dir: Path, out_zip: Path) -> tuple[Path, int]:
    """把各产品的 product.docx 与 catalog.docx、catalog.csv 打成一个 zip；返回（路径, 文件数）。"""
    index = _load_index(batch_dir)
    missing = [name for name in (CATALOG_DOCX, CATALOG_CSV) if not (batch_dir / name).is_file()]
    if missing:
        raise InputError(f"{batch_dir} 下缺少 {'、'.join(missing)}，请先运行 forge catalog")
    items: list[tuple[str, Path]] = []
    for product in index["products"]:
        directory = Path(product["out_dir"]).name
        document = batch_dir / directory / DOCUMENT_NAME
        if product.get("verdict") and document.is_file():
            items.append((f"{directory}/{DOCUMENT_NAME}", document))
    items.append((CATALOG_DOCX, batch_dir / CATALOG_DOCX))
    items.append((CATALOG_CSV, batch_dir / CATALOG_CSV))
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for arcname, path in items:
            archive.write(path, arcname)
    return out_zip, len(items)
