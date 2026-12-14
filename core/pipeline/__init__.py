"""流水线：平台运行器与垂直要实现的接口。"""

from .runner import (
    Artifact,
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
    "InputError",
    "RunContext",
    "RunResult",
    "Stage",
    "StageOutput",
    "Vertical",
    "run_vertical",
]
