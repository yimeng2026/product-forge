"""门禁：平台级的覆盖检查与交付决策。"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from core.rules.pack import RulePack

from .model import KIND_CONTRACT, KIND_RULE, Check, failed, passed


def coverage_checks(pack: RulePack, checks: Sequence[Check], declared_contracts: Iterable[str]) -> list[Check]:
    """确认证据没有漏项：每条规则、每个声明的契约都恰好有一条检查记录。"""
    rule_ids = [rule.id for rule in pack.rules]
    seen_rules = [check.id for check in checks if check.kind == KIND_RULE]
    missing_rules = sorted(set(rule_ids) - set(seen_rules))
    unknown_rules = sorted(set(seen_rules) - set(rule_ids))
    rule_check = (
        failed("gate:rule_coverage", "gate", "规则评估结果与规则包不一致", measured={"missing": missing_rules, "unexpected": unknown_rules})
        if missing_rules or unknown_rules
        else passed("gate:rule_coverage", "gate", f"规则包 {pack.ref} 的 {len(rule_ids)} 条规则均有评估结果", measured=len(rule_ids))
    )

    contract_ids = [f"contract:{ref}" for ref in declared_contracts]
    seen_contracts = [check.id for check in checks if check.kind == KIND_CONTRACT]
    missing_contracts = sorted(set(contract_ids) - set(seen_contracts))
    contract_check = (
        failed("gate:contract_coverage", "gate", "有声明的契约没有校验记录", measured={"missing": missing_contracts})
        if missing_contracts
        else passed("gate:contract_coverage", "gate", f"{len(contract_ids)} 个契约均有校验记录", measured=len(contract_ids))
    )

    ids = [check.id for check in checks]
    duplicates = sorted({check_id for check_id in ids if ids.count(check_id) > 1})
    unique_check = (
        failed("gate:check_ids_unique", "gate", "检查项 id 重复", measured={"duplicates": duplicates})
        if duplicates
        else passed("gate:check_ids_unique", "gate", f"{len(ids)} 个检查项 id 唯一", measured=len(ids))
    )
    return [rule_check, contract_check, unique_check]


def delivery_decision(verdict: str) -> dict[str, Any]:
    """只有 PASS 才允许打包交付。"""
    if verdict == "PASS":
        return {"status": "PACKAGED", "reason": None}
    return {"status": "BLOCKED", "reason": f"判定为 {verdict}，未生成交付包"}
