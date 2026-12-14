"""平台接口：垂直与各引擎确实满足 core 定义的 Protocol。"""

from __future__ import annotations

from core.delivery import Packager, ZipPackager
from core.geometry import CostModel, GuillotineNester, Nester, ProcessEngine
from core.pipeline import Vertical
from verticals.furniture.costing import FurnitureCostModel
from verticals.furniture.process import FurnitureProcessEngine


def test_vertical_satisfies_the_platform_protocol(vertical):
    assert isinstance(vertical, Vertical)
    assert [stage.id for stage in vertical.stages()] == ["decompose", "nest", "cost"]
    assert [stage.produces for stage in vertical.stages()] == ["panels", "nesting", "quote"]


def test_engines_satisfy_their_protocols(registry):
    assert isinstance(FurnitureProcessEngine(), ProcessEngine)
    assert isinstance(GuillotineNester(), Nester)
    assert isinstance(FurnitureCostModel(), CostModel)
    assert isinstance(ZipPackager(registry), Packager)


def test_every_rule_evaluator_is_registered_and_used(vertical, rule_pack):
    evaluators = vertical.rule_evaluators()
    assert set(evaluators) == {rule.id for rule in rule_pack.rules}
