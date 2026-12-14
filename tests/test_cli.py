"""命令行端到端：一条命令生成全部产物，以及退出码。"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

from core.evidence import sha256_file

from conftest import REPO_ROOT, SAMPLE_PATH, make_design


def run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    return subprocess.run([sys.executable, "-m", "core.cli", *args], cwd=cwd, env=env, capture_output=True, text=True)


def write_design(path: Path, design: dict) -> Path:
    path.write_text(json.dumps(design, ensure_ascii=False), encoding="utf-8")
    return path


def test_one_command_produces_all_artifacts(tmp_path):
    out_dir = tmp_path / "wardrobe"
    proc = run_cli("run", str(SAMPLE_PATH), "--out", str(out_dir), cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "判定 PASS" in proc.stdout

    expected = {
        "cutlist.csv",
        "nesting.json",
        "nesting.svg",
        "quote.json",
        "quote.md",
        "product.docx",
        "report.html",
        "evidence.json",
        "manifest.json",
        "delivery.zip",
    } | {f"S{index}.dxf" for index in range(1, 14)}  # 样例排版用 13 张大板
    assert {path.name for path in out_dir.iterdir()} == expected
    assert not (out_dir / "evidence.stale.json").exists()

    evidence = json.loads((out_dir / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["verdict"] == "PASS"
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    with zipfile.ZipFile(out_dir / "delivery.zip") as archive:
        assert set(archive.namelist()) == expected - {"delivery.zip"}
        assert archive.testzip() is None
        assert archive.read("evidence.json") == (out_dir / "evidence.json").read_bytes()
    assert manifest["evidence"]["sha256"] == sha256_file(out_dir / "evidence.json")
    assert {item["path"] for item in manifest["items"]} == {item["name"] for item in evidence["artifacts"]}

    with (out_dir / "cutlist.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 34
    assert sum(int(row["qty"]) for row in rows) == 45
    assert rows[0]["part_id"] == "C1.side.left"

    svg = (out_dir / "nesting.svg").read_text(encoding="utf-8")
    assert svg.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert svg.count('class="pf-sheet"') == 13

    report = (out_dir / "report.html").read_text(encoding="utf-8")
    assert report.startswith("<!doctype html>")
    assert "<svg" in report and "主卧衣柜" in report
    # 自包含：没有脚本、外链样式或外部资源引用
    assert not any(token in report for token in ("<script", "<link", "@import", "src=", "href="))


def test_verify_command_exit_codes(tmp_path):
    out_dir = tmp_path / "wardrobe"
    assert run_cli("run", str(SAMPLE_PATH), "--out", str(out_dir), cwd=tmp_path).returncode == 0
    ok = run_cli("verify", str(out_dir), cwd=tmp_path)
    assert ok.returncode == 0 and "证据仍然有效" in ok.stdout

    (out_dir / "quote.json").write_text("{}", encoding="utf-8")
    tampered = run_cli("verify", str(out_dir), cwd=tmp_path)
    assert tampered.returncode == 3
    assert "STALE" in tampered.stdout

    (out_dir / "evidence.json").unlink()
    assert run_cli("verify", str(out_dir), cwd=tmp_path).returncode == 4


def test_failing_design_exits_1_without_package(tmp_path):
    design = make_design()
    design["room"]["height"] = 1500  # 柜体比房间高
    out_dir = tmp_path / "out"
    proc = run_cli("run", str(write_design(tmp_path / "design.json", design)), "--out", str(out_dir), cwd=tmp_path)
    assert proc.returncode == 1
    assert "[FAIL] ROOM_FIT" in proc.stderr
    assert "未打包" in proc.stdout
    assert not (out_dir / "delivery.zip").exists()
    assert not (out_dir / "manifest.json").exists()
    evidence = json.loads((out_dir / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["verdict"] == "FAIL"
    assert evidence["delivery"]["status"] == "BLOCKED"
    assert (out_dir / "report.html").exists()


def test_not_verified_design_exits_2(tmp_path):
    design = make_design()
    design["hardware"] = [item for item in design["hardware"] if item["role"] != "connector"]
    out_dir = tmp_path / "out"
    proc = run_cli("run", str(write_design(tmp_path / "design.json", design)), "--out", str(out_dir), cwd=tmp_path)
    assert proc.returncode == 2
    assert "[NOT_VERIFIED] INV_HARDWARE_COMPLETE" in proc.stderr


def test_usage_errors_exit_4(tmp_path):
    assert run_cli("run", str(tmp_path / "missing.json"), "--out", str(tmp_path / "out"), cwd=tmp_path).returncode == 4
    unknown = write_design(tmp_path / "unknown.json", {"vertical": "sheet-metal"})
    proc = run_cli("run", str(unknown), "--out", str(tmp_path / "out"), cwd=tmp_path)
    assert proc.returncode == 4 and "未知垂直" in proc.stderr
    no_vertical = write_design(tmp_path / "bare.json", {"contract": "design.furniture@1.0.0"})
    proc = run_cli("run", str(no_vertical), "--out", str(tmp_path / "out"), cwd=tmp_path)
    assert proc.returncode == 4 and "vertical" in proc.stderr
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{", encoding="utf-8")
    assert run_cli("run", str(bad_json), "--out", str(tmp_path / "out"), cwd=tmp_path).returncode == 4


def test_custom_rule_pack_is_recorded(tmp_path):
    pack = REPO_ROOT / "verticals" / "furniture" / "rules" / "furniture-dfm.yaml"
    tightened = tmp_path / "strict.yaml"
    tightened.write_text(pack.read_text(encoding="utf-8").replace("threshold: 0.65", "threshold: 0.99"), encoding="utf-8")
    out_dir = tmp_path / "out"
    proc = run_cli("run", str(SAMPLE_PATH), "--out", str(out_dir), "--rules", str(tightened), cwd=tmp_path)
    assert proc.returncode == 0  # 利用率规则是 warning 级
    evidence = json.loads((out_dir / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["rule_pack"]["path"] == str(tightened)
    assert "SHEET_UTILIZATION_MIN" in proc.stderr
