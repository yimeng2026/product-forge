"""规则包：每条规则带 id、阈值、严重度、解释，可单独启停。

规则包是数据（JSON 或 YAML），随仓库版本化；评估逻辑由各垂直以代码提供。
运行证据会同时记录规则包的版本与内容摘要。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from core.contracts import ContractRegistry, parse_ref
from core.hashing import sha256_bytes
from core.paths import display_path

RULEPACK_CONTRACT = "rulepack@1.0.0"


class RulePackError(ValueError):
    """规则包无法加载或不合法。"""


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: str
    enabled: bool
    threshold: Any
    explain: str
    unit: str | None = None
    applies_to: str | None = None


@dataclass(frozen=True)
class RulePack:
    id: str
    version: str
    vertical: str
    title: str
    description: str
    rules: tuple[Rule, ...]
    path: str | None
    sha256: str

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.version}"

    @property
    def enabled_count(self) -> int:
        return sum(1 for rule in self.rules if rule.enabled)

    @property
    def disabled_count(self) -> int:
        return len(self.rules) - self.enabled_count

    def get(self, rule_id: str) -> Rule | None:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None


def _json_value(value: Any) -> Any:
    """把阈值规整为 JSON 可表示的值：对象的键一律转成字符串，其余非 JSON 类型转成字符串。

    YAML 会把 ``1000: 2`` 这样的键读成整数，规整后阈值在证据与报告中才能稳定序列化。
    """
    return json.loads(json.dumps(value, default=str))


def parse_rule_pack(data: Mapping[str, Any], registry: ContractRegistry, *, sha256: str, path: str | None = None) -> RulePack:
    issues = registry.validate(parse_ref(RULEPACK_CONTRACT), data)
    if issues:
        raise RulePackError("规则包不符合契约 rulepack@1.0.0：" + "；".join(str(issue) for issue in issues[:5]))
    ids = [item["id"] for item in data["rules"]]
    duplicates = sorted({rule_id for rule_id in ids if ids.count(rule_id) > 1})
    if duplicates:
        raise RulePackError("规则 id 重复：" + "、".join(duplicates))
    rules = tuple(
        Rule(
            id=item["id"],
            title=item["title"],
            severity=item["severity"],
            enabled=item["enabled"],
            threshold=_json_value(item["threshold"]),
            explain=item["explain"],
            unit=item.get("unit"),
            applies_to=item.get("applies_to"),
        )
        for item in data["rules"]
    )
    return RulePack(
        id=data["id"],
        version=data["version"],
        vertical=data["vertical"],
        title=data["title"],
        description=data.get("description", ""),
        rules=rules,
        path=path,
        sha256=sha256,
    )


def load_rule_pack(path: Path, registry: ContractRegistry) -> RulePack:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise RulePackError(f"无法读取规则包 {path}：{exc}") from exc
    suffix = path.suffix.lower()
    try:
        if suffix == ".json":
            data = json.loads(raw.decode("utf-8"))
        elif suffix in {".yaml", ".yml"}:
            data = yaml.safe_load(raw.decode("utf-8"))
        else:
            raise RulePackError(f"规则包需为 .yaml / .yml / .json，收到：{path.name}")
    except (UnicodeDecodeError, json.JSONDecodeError, yaml.YAMLError) as exc:
        raise RulePackError(f"规则包 {path} 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise RulePackError(f"规则包 {path} 的顶层必须是对象")
    return parse_rule_pack(data, registry, sha256=sha256_bytes(raw), path=display_path(path))
