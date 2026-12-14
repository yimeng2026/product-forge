"""契约注册表。

契约以 ``<name>/<version>.json`` 存放（例如 ``evidence/1.0.0.json``），
引用写作 ``name@version``。版本号是契约的一部分：同一份数据只有通过
指定版本的 Schema 才算符合契约。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

_REF = re.compile(r"^(?P<name>[a-z0-9][a-z0-9._-]*)@(?P<version>\d+\.\d+\.\d+)$")


@dataclass(frozen=True, order=True)
class ContractRef:
    name: str
    version: str

    def __str__(self) -> str:
        return f"{self.name}@{self.version}"


def parse_ref(ref: str) -> ContractRef:
    match = _REF.match(ref)
    if match is None:
        raise ValueError(f"契约引用应写作 name@x.y.z，收到：{ref!r}")
    return ContractRef(match["name"], match["version"])


@dataclass(frozen=True)
class ValidationIssue:
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message}

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


class ContractRegistry:
    def __init__(self) -> None:
        self._schemas: dict[ContractRef, dict[str, Any]] = {}

    def add_schema(self, ref: ContractRef, schema: dict[str, Any]) -> None:
        Draft202012Validator.check_schema(schema)
        self._schemas[ref] = schema

    def add_directory(self, directory: Path) -> list[ContractRef]:
        """加载 ``directory/<name>/<version>.json`` 形式的全部契约。"""
        added: list[ContractRef] = []
        for path in sorted(directory.glob("*/*.json")):
            try:
                ref = parse_ref(f"{path.parent.name}@{path.stem}")
            except ValueError as exc:
                raise ValueError(f"契约文件名不合法：{path}") from exc
            self.add_schema(ref, json.loads(path.read_text(encoding="utf-8")))
            added.append(ref)
        return added

    def has(self, ref: ContractRef) -> bool:
        return ref in self._schemas

    def schema(self, ref: ContractRef) -> dict[str, Any]:
        if ref not in self._schemas:
            raise KeyError(f"未注册的契约：{ref}")
        return self._schemas[ref]

    def validate(self, ref: ContractRef, instance: Any) -> list[ValidationIssue]:
        """返回全部违规项；空列表表示符合契约。"""
        validator = Draft202012Validator(self.schema(ref))
        issues = []
        for error in validator.iter_errors(instance):
            message = error.message
            if error.context:
                details = " | ".join(f"{sub.json_path}: {sub.message}" for sub in error.context[:4])
                message = f"{message} → {details}"
            issues.append(ValidationIssue(path=error.json_path, message=message))
        return sorted(issues, key=lambda issue: (issue.path, issue.message))

    def contracts(self) -> list[ContractRef]:
        return sorted(self._schemas)

    def latest(self, name: str) -> ContractRef | None:
        versions = [ref for ref in self._schemas if ref.name == name]
        return max(versions) if versions else None

    @classmethod
    def with_core_contracts(cls) -> "ContractRegistry":
        registry = cls()
        registry.add_directory(Path(__file__).parent / "schemas")
        return registry
