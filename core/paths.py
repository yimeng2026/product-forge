"""路径工具：把绝对路径写成可移植的相对路径，并在复核时还原。"""

from __future__ import annotations

from pathlib import Path


def platform_root() -> Path:
    """平台源码树根目录（core/ 与 verticals/ 的父目录）。"""
    return Path(__file__).resolve().parent.parent


def display_path(path: Path) -> str:
    """平台目录内的文件记为相对路径，其余按调用方给出的写法记录。"""
    try:
        return path.resolve().relative_to(platform_root()).as_posix()
    except ValueError:
        return str(path)


def resolve_path(text: str) -> Path | None:
    """还原 display_path 记录的路径；找不到时返回 None。"""
    path = Path(text)
    if path.is_absolute():
        return path if path.is_file() else None
    for base in (Path.cwd(), platform_root()):
        candidate = base / path
        if candidate.is_file():
            return candidate
    return None
