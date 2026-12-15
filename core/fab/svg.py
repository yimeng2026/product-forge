"""通用排版 SVG：按排版字典画出每张板的零件分布。"""

from __future__ import annotations

from typing import Any, Mapping

from core.reporting import escape


def render_nesting_svg(nesting: Mapping[str, Any], *, scale: float = 0.25) -> str:
    sheets = nesting["sheets"]
    spacing = float(nesting.get("spacing_mm", nesting.get("kerf_mm", 0.0)))
    trim = float(nesting.get("trim_mm", 0.0))
    gap = 40.0
    width = max(float(sheet["length_mm"]) for sheet in sheets) * scale + 2 * gap if sheets else 400.0
    height = sum(float(sheet["width_mm"]) * scale + gap * 2 for sheet in sheets) or 200.0
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width + 240:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width + 240:.0f} {height:.0f}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:"Noto Sans CJK SC","Microsoft YaHei",sans-serif;}</style>',
    ]
    offset = gap
    for sheet in sheets:
        length = float(sheet["length_mm"]) * scale
        board_width = float(sheet["width_mm"]) * scale
        parts.append(f'<g transform="translate({gap:.1f},{offset:.1f})">')
        parts.append(
            f'<rect x="0" y="0" width="{length:.1f}" height="{board_width:.1f}" fill="#f8fafc" stroke="#1f2937" stroke-width="1.5"/>'
        )
        for placement in sheet["placements"]:
            x = float(placement["x_mm"]) * scale
            y = float(placement["y_mm"]) * scale
            w = float(placement["length_mm"]) * scale
            h = float(placement["width_mm"]) * scale
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#e2e8f0" stroke="#334155" stroke-width="0.8"/>'
            )
            if w > 46 and h > 14:
                parts.append(
                    f'<text x="{x + 3:.1f}" y="{y + 11:.1f}" font-size="9" fill="#111827">{escape(placement["part_id"])}</text>'
                )
        parts.append("</g>")
        parts.append(
            f'<text x="{gap + length + 12:.1f}" y="{offset + 14:.1f}" font-size="12" fill="#111827">'
            f'{escape(sheet["sheet_id"])}　{escape(sheet["material_name"])}</text>'
        )
        parts.append(
            f'<text x="{gap + length + 12:.1f}" y="{offset + 30:.1f}" font-size="10" fill="#475569">'
            f'{float(sheet["length_mm"]):g}×{float(sheet["width_mm"]):g} mm，{len(sheet["placements"])} 件</text>'
        )
        offset += board_width + gap * 2
    parts.append(
        f'<text x="{gap:.1f}" y="{height - 10:.1f}" font-size="10" fill="#64748b">'
        f"排版示意：件间距 {spacing:g} mm，边料 {trim:g} mm</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
