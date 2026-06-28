"""CFI seed: >=15 CFI rules load and validate against the Rule schema (AGENTS_04)."""

from __future__ import annotations

from fany_rules.pack import load_pack
from fany_rules.rule import Rule, RuleActionType, RuleSource


def test_cfi_pack_loads_at_least_fifteen_rules(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    assert len(rules) >= 15, f"expected >=15 CFI rules, got {len(rules)}"


def test_every_cfi_rule_validates_against_schema(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    assert rules
    for rule in rules:
        # Re-validate: load_pack already constructs Rule, but this asserts the
        # schema is the gate (a malformed manifest would have raised on load).
        assert isinstance(rule, Rule)
        assert rule.id
        assert rule.version
        assert rule.name
        assert rule.ifrs_ref
        assert rule.source is RuleSource.CFI_BASE
        assert rule.action.type in (RuleActionType.ADJUSTMENT, RuleActionType.FLAG)
        if rule.action.type is RuleActionType.FLAG:
            assert rule.action.category
            assert rule.action.recommended_verification


def test_cfi_pack_has_both_adjustments_and_flags(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    types = {r.action.type for r in rules}
    assert RuleActionType.ADJUSTMENT in types
    assert RuleActionType.FLAG in types


def test_cfi_pack_rule_ids_are_unique(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    ids = [r.id for r in rules]
    assert len(ids) == len(set(ids)), "duplicate rule ids in CFI pack"


def test_invalid_manifest_with_unknown_operator_is_rejected(tmp_path) -> None:
    bad = tmp_path / "bad.yml"
    bad.write_text(
        """
id: cfi.bad.unknown_op
version: "1.0.0"
name: Bad rule
ifrs_ref: IAS 1
condition:
  op: and
  args:
    - { op: does_not_exist, value: true }
action:
  type: adjustment
  confidence_weight: 0.5
rationale: should not load
source: cfi-base
""".strip()
    )
    import pytest

    with pytest.raises(KeyError, match="unknown rule DSL operator"):
        load_pack(tmp_path)
