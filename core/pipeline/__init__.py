"""流水线：平台运行器、批量运行与垂直要实现的接口。"""

from .batch import BatchItem, BatchResult, run_batch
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
    "Document",
    "InputError",
    "RunContext",
    "RunResult",
    "Stage",
    "StageOutput",
    "Vertical",
    "run_batch",
    "run_vertical",
]
