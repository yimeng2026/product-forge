"""批量运行：产出数量、汇总索引、单个失败不阻塞其他、并行与串行一致、退出码。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from core.pipeline import InputError, run_batch

from conftest import REPO_ROOT, SAMPLE_PATH, make_design

SAMPLES_DIR = REPO_ROOT / "verticals" / "furniture" / "samples"


def test_batch_runs_every_sample_into_its_own_directory(tmp_path):
    result = run_batch(SAMPLES_DIR, tmp_path / "out")
    assert [Path(item.spec).name for item in result.items] == ["bookcase.json", "desk.json", "wardrobe.json"]
    assert result.exit_code == 0
    assert result.failures == []
    assert [item.name for item in result.items] == ["书房书柜", "书房书桌", "主卧衣柜"]
    assert [item.category for item in result.items] == ["书柜", "书桌", "衣柜"]
    assert all(item.size and "×" in item.size for item in result.items)

    index = json.loads(result.index_path.read_text(encoding="utf-8"))
    assert (index["total"], index["succeeded"], index["failed"]) == (3, 3, 0)
    assert [product["spec"] for product in index["products"]] == [item.spec for item in result.items]

    html = result.html_path.read_text(encoding="utf-8")
    for item in result.items:
        product_dir = result.out_dir / Path(item.out_dir).name
        assert item.verdict == "PASS" and item.packaged
        assert item.quote_total > 0 and item.currency == "CNY"
        for name in ("cutlist.csv", "nesting.svg", "product.docx", "report.html", "evidence.json", "delivery.zip"):
            assert (product_dir / name).is_file()
        assert item.files == len([path for path in product_dir.iterdir() if path.is_file()])
        assert f'href="{product_dir.name}/product.docx"' in html
    assert not (result.out_dir / "index.json").parent.joinpath("bookcase", "index.json").exists()


def test_batch_continues_after_failures(tmp_path):
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "wardrobe.json").write_text(SAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    (specs / "broken.json").write_text("{ 不是 JSON", encoding="utf-8")
    failing = make_design()
    failing["room"]["height"] = 1500  # 柜体比房间高：判定 FAIL，不打包
    (specs / "failing.json").write_text(json.dumps(failing, ensure_ascii=False), encoding="utf-8")

    result = run_batch(specs, tmp_path / "out")
    items = {Path(item.spec).name: item for item in result.items}
    assert set(items) == {"wardrobe.json", "broken.json", "failing.json"}
    assert items["wardrobe.json"].ok  # 其他规格不受失败影响
    assert (result.out_dir / "wardrobe" / "delivery.zip").is_file()
    assert items["broken.json"].error is not None and items["broken.json"].verdict is None
    assert items["failing.json"].verdict == "FAIL" and not items["failing.json"].packaged
    assert items["failing.json"].error is None

    index = json.loads(result.index_path.read_text(encoding="utf-8"))
    assert (index["total"], index["succeeded"], index["failed"]) == (3, 1, 2)
    assert result.exit_code == 1


def test_batch_needs_at_least_one_spec(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(InputError):
        run_batch(empty, tmp_path / "out")
    with pytest.raises(InputError):
        run_batch(SAMPLES_DIR, tmp_path / "out", jobs=0)


def test_parallel_batch_matches_serial_batch(tmp_path):
    def snapshot(result):
        return [{key: value for key, value in asdict(item).items() if key != "out_dir"} for item in result.items]

    serial = run_batch(SAMPLES_DIR, tmp_path / "serial")
    parallel = run_batch(SAMPLES_DIR, tmp_path / "parallel", jobs=3)
    assert parallel.exit_code == serial.exit_code == 0
    assert snapshot(parallel) == snapshot(serial)
    assert [item.out_dir for item in parallel.items] == [item.out_dir.replace("/serial/", "/parallel/") for item in serial.items]


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    return subprocess.run([sys.executable, "-m", "core.cli", *args], cwd=cwd, env=env, capture_output=True, text=True)


def test_batch_command_exit_codes(tmp_path):
    ok = run_cli("batch", str(SAMPLES_DIR), "--out", str(tmp_path / "all"), cwd=tmp_path)
    assert ok.returncode == 0, ok.stderr
    assert "汇总：共 3 个，成功 3 个，失败 0 个" in ok.stdout

    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "broken.json").write_text("[]", encoding="utf-8")
    failed = run_cli("batch", str(specs), "--out", str(tmp_path / "some"), cwd=tmp_path)
    assert failed.returncode == 1
    assert "[ERROR]" in failed.stdout and "失败 1 个" in failed.stdout
