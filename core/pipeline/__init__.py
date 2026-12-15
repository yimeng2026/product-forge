"""流水线：平台运行器、批量运行、总目录与垂直要实现的接口。"""

from .batch import BatchItem, BatchResult, run_batch
from .catalog import CatalogResult, CatalogRow, build_catalog, pack_documents
from .runner import (
    Artifact,
    Document,
    InputError,
    RunContext,
    RunResult,
    Stage,
    StageOutput,
    Vertical,
    run_vertical,
)

__all__ = [
    "Artifact",
    "BatchItem",
    "BatchResult",
    "CatalogResult",
    "CatalogRow",
    "Document",
    "InputError",
    "RunContext",
    "RunResult",
    "Stage",
    "StageOutput",
    "Vertical",
    "build_catalog",
    "pack_documents",
    "run_batch",
    "run_vertical",
]
