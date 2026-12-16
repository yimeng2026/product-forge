"""报价侧通用构件：金额取整、工时行、按件计价行与报价单 Markdown。

各垂直的报价模型共用同一套取整口径（先转 float 再加 0.0，避免 -0.0）与计价行结构；
这里只放与领域无关的部分，行为与各垂直原有实现逐字一致。
"""

from __future__ import annotations

from typing import Any, Mapping


def money(value: float, digits: int = 2) -> float:
    return round(float(value) + 0.0, digits)


def labor_line(line_id: str, label: str, detail: str, hours: float, labor: float) -> dict[str, Any]:
    return {
        "id": line_id,
        "label": label,
        "detail": detail,
        "quantity": money(hours, 3),
        "unit": "h",
        "unit_price": labor,
        "amount": money(hours * labor),
    }


def piece_line(line_id: str, label: str, quantity: int, price: float, unit: str) -> dict[str, Any]:
    return {
        "id": line_id,
        "label": label,
        "detail": f"{quantity} {unit}",
        "quantity": quantity,
        "unit": unit,
        "unit_price": price,
        "amount": money(quantity * price),
    }


def render_quote_md(quote: Mapping[str, Any]) -> str:
    lines = [
        f"# 报价单：{quote['project']}",
        "",
        f"币种：{quote['currency']}　合计：**{quote['total']:,.2f}**",
        "",
        "| 项目 | 数量 | 单位 | 单价 | 金额 |",
        "| --- | ---: | --- | ---: | ---: |",
    ]
    for line in quote["lines"]:
        lines.append(f"| {line['label']} | {line['quantity']:g} | {line['unit']} | {line['unit_price']:,.2f} | {line['amount']:,.2f} |")
    lines += [
        "",
        f"- 直接成本：{quote['direct_cost']:,.2f}",
        f"- 管理费：{quote['overhead']:,.2f}",
        f"- 毛利：{quote['margin']:,.2f}",
        f"- 税：{quote['tax']:,.2f}",
        f"- 合计：{quote['total']:,.2f}",
        "",
    ]
    return "\n".join(lines)
