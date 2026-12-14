"""收尾核对：整轮测试没有改动仓库工作树。"""

from __future__ import annotations

import pytest

from conftest import git_status


def test_tests_do_not_pollute_working_tree(tree_snapshot):
    if tree_snapshot is None:
        pytest.skip("不在 git 仓库中，无法核对工作树")
    assert git_status() == tree_snapshot, "测试过程中工作树发生了变化（新增、修改或删除了文件）"
