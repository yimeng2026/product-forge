"""测试夹具。

所有测试只向 pytest 提供的临时目录写文件，不改动仓库工作树
（由 tests/test_zz_workspace_hygiene.py 在会话结束时核对）。
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable

import pytest

from core.contracts import ContractRegistry
from core.pipeline import BatchResult, RunResult, run_batch, run_vertical
from core.rules import RulePack, load_rule_pack
from verticals import load_vertical

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = REPO_ROOT / "verticals" / "furniture" / "samples" / "wardrobe.json"
SEED = 20261215


def make_design(**overrides: Any) -> dict[str, Any]:
    """最小设计：一节 800×500×2000 的柜体，2 扇木纹门、2 块层板、1 个横纹内抽屉。

    尺寸都取整，便于在测试里手算期望值。
    """
    design: dict[str, Any] = {
        "contract": "design.furniture@1.0.0",
        "vertical": "furniture",
        "project": {"name": "测试柜"},
        "room": {"width": 3000, "depth": 1000, "height": 2600},
        "materials": [
            {
                "id": "M18",
                "name": "18mm 板",
                "thickness": 18,
                "sheet": {"length": 2440, "width": 1220},
                "grain": False,
                "price_per_sheet": 100.0,
                "density_kg_m3": 600,
            },
            {
                "id": "M18G",
                "name": "18mm 木纹板",
                "thickness": 18,
                "sheet": {"length": 2440, "width": 1220},
                "grain": True,
                "price_per_sheet": 150.0,
                "density_kg_m3": 650,
            },
            {
                "id": "M5",
                "name": "5mm 背板",
                "thickness": 5,
                "sheet": {"length": 2440, "width": 1220},
                "grain": False,
                "price_per_sheet": 40.0,
            },
        ],
        "hardware": [
            {"id": "H_HINGE", "role": "hinge", "name": "铰链", "unit": "只", "unit_price": 5.0},
            {"id": "H_SLIDE", "role": "slide", "name": "滑轨", "unit": "副", "unit_price": 20.0, "slide_length": 400},
            {"id": "H_PIN", "role": "shelf_pin", "name": "层板托", "unit": "粒", "unit_price": 0.5},
            {"id": "H_CONN", "role": "connector", "name": "连接件", "unit": "套", "unit_price": 1.0},
        ],
        "edge_banding": {
            "bands": [{"id": "EB1", "name": "1mm 封边", "thickness": 1.0, "price_per_m": 1.0}],
            "defaults": {"carcass_front": "EB1", "shelf_front": "EB1", "door": "EB1"},
        },
        "grain": {"sheet_direction": "length", "default_door": "vertical", "default_carcass": "length"},
        "process": {"kerf": 4.0, "trim": 10.0},
        "pricing": {
            "currency": "CNY",
            "cutting_per_part": 1.0,
            "drilling_per_hole": 0.5,
            "banding_per_m": 1.0,
            "assembly_per_cabinet": 50.0,
            "overhead_rate": 0.1,
            "margin_rate": 0.2,
            "tax_rate": 0.13,
        },
        "cabinets": [
            {
                "id": "C1",
                "name": "测试柜",
                "x": 0,
                "z": 0,
                "width": 800,
                "depth": 500,
                "height": 2000,
                "material": "M18",
                "back_material": "M5",
                "carcass": {"shelf_count": 2},
                "doors": [
                    {"id": "D1", "hinge": "left", "material": "M18G"},
                    {"id": "D2", "hinge": "right", "material": "M18G"},
                ],
                "drawers": [
                    {
                        "id": "DR1",
                        "front_height": 200,
                        "box_height": 150,
                        "box_depth": 400,
                        "slide": "H_SLIDE",
                        "front_material": "M18G",
                        "grain": "horizontal",
                    }
                ],
            }
        ],
    }
    design.update(copy.deepcopy(overrides))
    return design


def git_status() -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "status", "--porcelain", "--untracked-files=all"],
        capture_output=True,
        text=True,
    )
    return proc.stdout if proc.returncode == 0 else None


@pytest.fixture(scope="session", autouse=True)
def tree_snapshot() -> str | None:
    """会话开始时的工作树状态，供收尾测试比对。"""
    return git_status()


@pytest.fixture(scope="session")
def vertical():
    return load_vertical("furniture")


@pytest.fixture(scope="session")
def registry(vertical) -> ContractRegistry:
    registry = ContractRegistry.with_core_contracts()
    registry.add_directory(vertical.contract_directory)
    return registry


@pytest.fixture(scope="session")
def rule_pack(vertical, registry) -> RulePack:
    return load_rule_pack(vertical.default_rule_pack, registry)


@pytest.fixture(scope="session")
def sample_design() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def sample_run(vertical, tmp_path_factory) -> RunResult:
    out_dir = tmp_path_factory.mktemp("sample") / "out"
    return run_vertical(vertical, SAMPLE_PATH, out_dir)


@pytest.fixture
def run_design(vertical, tmp_path) -> Callable[..., RunResult]:
    """把设计写到临时目录并运行整条流水线。"""

    def _run(design: dict[str, Any], *, rule_pack_path: Path | None = None, name: str = "design.json") -> RunResult:
        input_path = tmp_path / name
        input_path.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
        return run_vertical(vertical, input_path, tmp_path / "out", rule_pack_path=rule_pack_path)

    return _run


def checks_by_id(evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {check["id"]: check for check in evidence["checks"]}


@pytest.fixture(scope="session")
def batch_100(tmp_path_factory) -> BatchResult:
    """生成 100 个规格并批量跑完，供生成器、目录与打包的测试共用。"""
    specs_dir = tmp_path_factory.mktemp("specs")
    for name, design in load_vertical("furniture").generate(count=100, seed=SEED):
        (specs_dir / name).write_text(json.dumps(design, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return run_batch(specs_dir, tmp_path_factory.mktemp("batch"), jobs=min(4, os.cpu_count() or 1))
