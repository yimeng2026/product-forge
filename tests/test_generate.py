"""规格生成器：数量与品类分布、确定性、契约合法、取值有变化，以及 100 个规格批量全部通过。"""

from __future__ import annotations

import collections
import json
import os
import subprocess
import sys
from pathlib import Path

from core.contracts import parse_ref
from core.evidence import sha256_file
from verticals.furniture.generator import CATEGORIES, category_of, generate_specs, summarize_design

from conftest import REPO_ROOT, SEED

EXPECTED = {label: 10 for _, label in CATEGORIES}


def test_ten_categories_are_evenly_split():
    specs = generate_specs(100, SEED)
    assert len(specs) == 100
    assert len({name for name, _ in specs}) == 100
    assert collections.Counter(category_of(name) for name, _ in specs) == EXPECTED
    assert {name.rsplit("-", 1)[0] for name, _ in specs} == {key for key, _ in CATEGORIES}
    assert all(name.endswith(".json") for name, _ in specs)


def test_count_that_is_not_a_multiple_of_ten_is_distributed_in_category_order():
    counts = collections.Counter(category_of(name) for name, _ in generate_specs(23, SEED))
    assert counts == {label: 3 if index < 3 else 2 for index, (_, label) in enumerate(CATEGORIES)}


def test_same_seed_reproduces_identical_specs_and_another_seed_differs():
    first = generate_specs(100, SEED)
    second = generate_specs(100, SEED)
    other = generate_specs(100, SEED + 1)
    assert [json.dumps(design, ensure_ascii=False) for _, design in first] == [
        json.dumps(design, ensure_ascii=False) for _, design in second
    ]
    assert first != other
    # 每个规格用独立的随机序列：多生成出来的规格不改变已有规格
    assert dict(generate_specs(10, SEED))["wardrobe-001.json"] == dict(first)["wardrobe-001.json"]


def test_every_spec_validates_against_the_input_contract(registry):
    for name, design in generate_specs(100, SEED):
        assert registry.validate(parse_ref("design.furniture@1.0.0"), design) == [], name


def test_specs_vary_in_size_doors_drawers_shelves_materials_and_colours():
    designs = [design for _, design in generate_specs(100, SEED)]
    cabinets = [cabinet for design in designs for cabinet in design["cabinets"]]
    assert len({summarize_design(design, "x.json")["size"] for design in designs}) >= 40
    assert len({cabinet["width"] for cabinet in cabinets}) >= 8
    assert {len(cabinet.get("doors", [])) for cabinet in cabinets} == {0, 1, 2}
    assert len({len(cabinet.get("drawers", [])) for cabinet in cabinets}) >= 4
    assert len({cabinet["carcass"].get("shelf_count", 0) for cabinet in cabinets}) >= 5
    assert len({material["name"] for design in designs for material in design["materials"]}) >= 10
    assert len({design["project"]["name"] for design in designs}) == 100


def test_batch_of_one_hundred_passes_with_complete_packages(batch_100):
    assert len(batch_100.items) == 100
    assert batch_100.exit_code == 0
    assert batch_100.failures == []
    assert collections.Counter(item.category for item in batch_100.items) == EXPECTED
    for item in batch_100.items:
        product_dir = batch_100.out_dir / Path(item.out_dir).name
        assert item.verdict == "PASS" and item.packaged
        assert item.size and item.quote_total > 0
        for name in ("cutlist.csv", "nesting.svg", "product.docx", "report.html", "evidence.json", "manifest.json", "delivery.zip"):
            assert (product_dir / name).is_file(), f"{product_dir.name}/{name}"
        assert list(product_dir.glob("S*.dxf"))
        evidence = json.loads((product_dir / "evidence.json").read_text(encoding="utf-8"))
        assert not any(check["status"] == "FAIL" and check["severity"] == "error" for check in evidence["checks"])
        recorded = {artifact["name"]: artifact["sha256"] for artifact in evidence["artifacts"]}
        assert recorded["product.docx"] == sha256_file(product_dir / "product.docx")


def test_generate_command_writes_the_specs(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    command = [sys.executable, "-m", "core.cli", "generate", "--count", "20", "--seed", "7", "--out", str(tmp_path / "specs")]
    proc = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "已生成 20 个规格（种子 7）" in proc.stdout
    assert len(list((tmp_path / "specs").glob("*.json"))) == 20

    command[command.index("20")] = "0"
    assert subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True).returncode == 4
