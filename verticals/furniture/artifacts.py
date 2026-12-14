"""家具垂直的产物渲染：cutlist.csv、排版图 SVG、报价单 Markdown。"""

from __future__ import annotations

import csv
import io
from typing import Any, Mapping, Sequence

from core.reporting import escape

from .model import EDGE_KEYS, Material, Panel

CUTLIST_COLUMNS = (
    "part_id",
    "cabinet_id",
    "role",
    "name",
    "material_id",
    "material_name",
    "thickness_mm",
    "length_mm",
    "width_mm",
    "qty",
    "grain_aligned",
    "band_L1",
    "band_L2",
    "band_W1",
    "band_W2",
    "hole_count",
    "area_m2",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_PALETTE = ("#dbeafe", "#fde68a", "#bbf7d0", "#fecaca", "#e9d5ff", "#fed7aa", "#bae6fd", "#d9f99d")
_CATEGORY_LABELS = {
    "material": "板材",
    "edge_band": "封边",
    "hardware": "五金",
    "machining": "加工",
    "assembly": "组装",
}
_TOTAL_LABELS = (
    ("cost_subtotal", "成本小计"),
    ("overhead", "管理费"),
    ("cost_total", "成本合计"),
    ("margin", "毛利"),
    ("price_excl_tax", "不含税价"),
    ("tax", "税额"),
    ("total", "报价总额"),
)
_SVG_STYLE = (
    "<style>"
    ".pf-sheet{fill:#fff;stroke:#111827;stroke-width:1}"
    ".pf-usable{fill:none;stroke:#9ca3af;stroke-dasharray:4 3}"
    ".pf-part{stroke:#374151;stroke-width:.6}"
    ".pf-label{font-size:10px;fill:#111827;text-anchor:middle}"
    ".pf-dims{font-size:9px;fill:#4b5563;text-anchor:middle}"
    ".pf-title{font-size:13px;fill:#111827;font-weight:600}"
    ".pf-legend{font-size:12px;fill:#374151}"
    ".pf-grain{stroke:#6b7280;stroke-width:.8;fill:none}"
    "</style>"
)


def _num(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _cell(text: str) -> str:
    """自由文本单元格：防止以公式前缀开头的内容被表格软件当作公式执行。"""
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def render_cutlist_csv(panels: Sequence[Panel], materials: Mapping[str, Material]) -> str:
    """板件清单。带 BOM 的 UTF-8，Excel 直接打开不乱码。"""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CUTLIST_COLUMNS)
    for panel in panels:
        row = panel.to_dict()
        writer.writerow(
            [
                row["id"],
                row["cabinet_id"],
                row["role"],
                _cell(row["name"]),
                row["material_id"],
                _cell(materials[panel.material_id].name),
                _num(row["thickness_mm"]),
                _num(row["length_mm"]),
                _num(row["width_mm"]),
                row["qty"],
                "yes" if row["grain_aligned"] else "no",
                *(row["bands"].get(edge, "") for edge in EDGE_KEYS),
                len(row["holes"]),
                f"{row['area_m2']:.6f}",
            ]
        )
    return "\ufeff" + buffer.getvalue()


def render_nesting_svg(nesting: Mapping[str, Any], *, scale: float = 0.4) -> str:
    """排版图：每张大板一栏，虚线为修边后的可用区，箭头表示纹理方向。"""
    sheets = nesting["sheets"]
    margin, title_height, gap, legend_height = 36.0, 26.0, 34.0, 30.0
    width = 2 * margin + max((sheet["length_mm"] for sheet in sheets), default=600.0) * scale
    colors = {
        material_id: _PALETTE[index % len(_PALETTE)]
        for index, material_id in enumerate(sorted({sheet["material_id"] for sheet in sheets}))
    }
    trim = nesting["trim_mm"]
    body: list[str] = []
    y = margin
    if not sheets:
        body.append(f'<text x="{margin:g}" y="{y + 14:g}" class="pf-title">没有可排版的板材</text>')
        y += title_height
    for sheet in sheets:
        length, sheet_width = sheet["length_mm"], sheet["width_mm"]
        used = sum(item["length_mm"] * item["width_mm"] for item in sheet["placements"])
        title = (
            f"{sheet['sheet_id']} · {sheet['material_name']} · {_num(length)}×{_num(sheet_width)} mm · "
            f"{len(sheet['placements'])} 件 · 利用率 {used / (length * sheet_width):.1%}"
        )
        body.append(f'<text x="{margin:g}" y="{y + 14:g}" class="pf-title">{escape(title)}</text>')
        y += title_height
        body.append(f'<g transform="translate({margin:g},{y:g})">')
        body.append(f'<rect width="{length * scale:g}" height="{sheet_width * scale:g}" class="pf-sheet"/>')
        body.append(
            f'<rect x="{trim * scale:g}" y="{trim * scale:g}" width="{(length - 2 * trim) * scale:g}" '
            f'height="{(sheet_width - 2 * trim) * scale:g}" class="pf-usable"/>'
        )
        for item in sheet["placements"]:
            px, py = item["x_mm"] * scale, item["y_mm"] * scale
            pw, ph = item["length_mm"] * scale, item["width_mm"] * scale
            tooltip = (
                f"{item['part_id']}#{item['instance']} · {item['part_name']} · "
                f"{_num(item['length_mm'])}×{_num(item['width_mm'])} mm"
                + (" · 已旋转" if item["rotated"] else "")
                + (" · 顺纹" if item["grain_aligned"] else "")
            )
            body.append(f'<g><title>{escape(tooltip)}</title>')
            body.append(
                f'<rect x="{px:g}" y="{py:g}" width="{pw:g}" height="{ph:g}" class="pf-part" fill="{colors[sheet["material_id"]]}"/>'
            )
            if pw >= 50 and ph >= 26:
                limit = max(1, int((pw - 6) / 5.8))
                label = item["part_id"] if len(item["part_id"]) <= limit else item["part_id"][: limit - 1] + "…"
                cx, cy = px + pw / 2, py + ph / 2
                body.append(f'<text x="{cx:g}" y="{cy - 1:g}" class="pf-label">{escape(label)}</text>')
                if ph >= 38:
                    dims = f"{_num(item['length_mm'])}×{_num(item['width_mm'])}" + ("↻" if item["rotated"] else "")
                    body.append(f'<text x="{cx:g}" y="{cy + 10:g}" class="pf-dims">{escape(dims)}</text>')
            if item["grain_aligned"] and pw >= 30 and ph >= 14:
                body.append(f'<path d="M{px + 4:g} {py + 7:g} h16 m-5 -3 l5 3 l-5 3" class="pf-grain"/>')
            body.append("</g>")
        body.append("</g>")
        y += sheet_width * scale + gap

    x = margin
    for material_id, color in colors.items():
        name = next(sheet["material_name"] for sheet in sheets if sheet["material_id"] == material_id)
        body.append(f'<rect x="{x:g}" y="{y:g}" width="14" height="10" class="pf-part" fill="{color}"/>')
        body.append(f'<text x="{x + 20:g}" y="{y + 9:g}" class="pf-legend">{escape(name)}</text>')
        x += 20 + len(name) * 12 + 24
    height = y + legend_height
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="排版图">'
        f'{_SVG_STYLE}{"".join(body)}</svg>'
    )


def _money(value: float) -> str:
    return f"{value:,.2f}"


def render_quote_md(quote: Mapping[str, Any]) -> str:
    """报价单（Markdown）。"""
    lines = [f"# 报价单：{quote['project']}", "", f"币种：{quote['currency']}", "", "## 用料", ""]
    lines.append("| 板材 | 厚度 mm | 张数 | 板材面积 m² | 板件面积 m² | 利用率 |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for item in quote["usage"]:
        lines.append(
            f"| {item['material_name']} | {_num(item['thickness_mm'])} | {item['sheets']} | "
            f"{item['sheet_area_m2']:.3f} | {item['parts_area_m2']:.3f} | {item['utilization']:.1%} |"
        )
    lines += ["", "## 报价明细", "", "| 类别 | 项目 | 数量 | 单位 | 单价 | 金额 |", "|---|---|---:|---|---:|---:|"]
    for line in quote["lines"]:
        quantity = _num(line["quantity"]) if line["quantity"] % 1 else str(int(line["quantity"]))
        lines.append(
            f"| {_CATEGORY_LABELS[line['category']]} | {line['description']} | {quantity} | {line['unit']} | "
            f"{_money(line['unit_price'])} | {_money(line['amount'])} |"
        )
    lines += ["", "## 合计", "", "| 项目 | 金额 |", "|---|---:|"]
    for key, label in _TOTAL_LABELS:
        lines.append(f"| {label} | {_money(quote['totals'][key])} |")
    if quote["missing_hardware"]:
        lines += ["", f"> 缺少以下五金报价，金额不完整：{'、'.join(quote['missing_hardware'])}"]
    return "\n".join(lines) + "\n"
