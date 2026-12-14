"""语义契约：带版本的 JSON Schema 注册与校验。"""

from .registry import ContractRef, ContractRegistry, ValidationIssue, parse_ref

__all__ = ["ContractRef", "ContractRegistry", "ValidationIssue", "parse_ref"]
