"""规格生成器的通用均分：把总数量按品类顺序尽量均分，余数分给靠前的品类。"""

from __future__ import annotations

from typing import Any, Sequence


def split_counts(count: int, categories: Sequence[Any]) -> list[tuple[Any, Any, int]]:
    """返回（品类键, 品类名, 该品类数量）；数量不足 1 时报错。"""
    if count < 1:
        raise ValueError("数量必须为正整数")
    base, extra = divmod(count, len(categories))
    return [
        (key, label, base + (1 if position < extra else 0))
        for position, (key, label) in enumerate(categories)
    ]
