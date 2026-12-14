"""交付打包接口。

平台只定义“打包请求/结果”，具体打包方式（zip、上传对象存储等）由实现决定。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Sequence, runtime_checkable


class DeliveryError(RuntimeError):
    """交付包无法生成。"""


@dataclass(frozen=True)
class Deliverable:
    name: str
    path: Path
    role: str
    media_type: str
    sha256: str
    bytes: int


@dataclass(frozen=True)
class PackageRequest:
    out_dir: Path
    run_id: str
    created_at: str
    vertical: dict[str, Any]
    verdict: str
    evidence_name: str
    evidence_sha256: str
    evidence_bytes: int
    items: Sequence[Deliverable]


@dataclass(frozen=True)
class PackageResult:
    manifest_path: Path
    package_path: Path
    manifest: dict[str, Any]


@runtime_checkable
class Packager(Protocol):
    def package(self, request: PackageRequest) -> PackageResult:
        """生成交付清单与交付包；产物与证据不一致时必须抛出 DeliveryError。"""
