"""Rule pack loader (AGENTS_04).

Loads YAML rule manifests from ``data/rules/<pack>/`` and validates each one
against the ``Rule`` schema + the frozen operator vocabulary (a manifest with
an unknown operator is refused at load time so a release can never include a
rule the engine cannot evaluate).

It also refuses a rule that can never fire (REVIEW_OPUS_OCT C4): every
canonical name it matches must be one the IFRS normaliser can emit, every
``line_item.extra`` key one the extraction pipeline writes, and the rule must
be anchored on a line-item canonical or on disclosure text.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from fany_config.financials import LINE_ITEM_EXTRA_KEYS
from fany_config.ifrs_vocabulary import emittable_canonicals

from fany_rules.operators import REGISTRY
from fany_rules.rule import Rule, RuleStatus

log = logging.getLogger("fany_rules.pack")


def load_manifest(path: str | Path) -> Rule:
    """Load + validate a single YAML rule manifest."""
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"rule manifest {path} did not parse to a mapping")
    rule = Rule(**data)
    # Validate the condition + action DSL trees against the operator registry.
    # A rule with an unknown operator must fail at load, not at fire time.
    _validate_dsl(rule.condition)
    if rule.action.delta is not None:
        _validate_dsl(rule.action.delta)
    if rule.action.impact_estimate is not None:
        _validate_dsl(rule.action.impact_estimate)
    # Seed rules enter the store as DRAFT; the release decides ACTIVITY.
    return rule.model_copy(update={"status": RuleStatus.DRAFT})


def load_pack(pack_dir: str | Path, *, vocabulary: frozenset[str] | None = None) -> list[Rule]:
    """Load every ``*.yml`` rule manifest under ``pack_dir``.

    Returns the rules sorted by ``(id, version)`` for deterministic loading.
    Raises if any manifest fails validation or can never fire (a release can
    never include an invalid or dead rule). ``vocabulary`` defaults to the
    canonicals the IFRS normaliser can emit.
    """
    root = Path(pack_dir)
    if not root.is_dir():
        return []
    vocab = vocabulary if vocabulary is not None else emittable_canonicals()
    rules: list[Rule] = []
    problems: list[str] = []
    for path in sorted(root.glob("*.yml")):
        rule = load_manifest(path)
        problems.extend(f"{rule.id}: {p}" for p in unreachable_reasons(rule, vocab))
        rules.append(rule)
    if problems:
        raise ValueError("unreachable rules in pack:\n  " + "\n  ".join(problems))
    rules.sort(key=lambda r: (r.id, r.version))
    return rules


def unreachable_reasons(rule: Rule, vocabulary: frozenset[str]) -> list[str]:
    """Why ``rule`` can never fire against an extracted graph (empty = reachable)."""
    canonicals: set[str] = set()
    extra_keys: set[str] = set()
    _collect(rule.condition, canonicals, extra_keys)
    for spec in (rule.action.delta, rule.action.impact_estimate):
        if spec is not None:
            _collect(spec, canonicals, extra_keys)
    reasons = [
        f"canonical {c!r} is never emitted by the IFRS normaliser"
        for c in sorted(canonicals - vocabulary)
    ]
    reasons += [
        f"extra key {k!r} is never written by extraction"
        for k in sorted(extra_keys - LINE_ITEM_EXTRA_KEYS)
    ]
    anchor = rule.condition
    if anchor.get("op") == "and" and anchor.get("args"):
        anchor = anchor["args"][0]
    if anchor.get("op") not in {"line_item.matches_canonical", "disclosure.text_contains"}:
        reasons.append("condition is not anchored on a line-item canonical or disclosure text")
    return reasons


def _collect(spec: Any, canonicals: set[str], extra_keys: set[str]) -> None:
    if isinstance(spec, dict):
        op = spec.get("op")
        if op in {"line_item.matches_canonical", "relative.value"}:
            wanted = spec.get("canonical")
            if isinstance(wanted, str):
                canonicals.add(wanted)
            elif isinstance(wanted, list):
                canonicals.update(str(c) for c in wanted)
        elif op == "line_item.extra":
            extra_keys.add(str(spec.get("key")))
        for value in spec.values():
            _collect(value, canonicals, extra_keys)
    elif isinstance(spec, list):
        for item in spec:
            _collect(item, canonicals, extra_keys)


def _validate_dsl(spec: Any) -> None:
    """Recursively check every ``op`` name in a DSL tree is registered."""
    if isinstance(spec, dict):
        name = spec.get("op")
        if name is not None:
            if name not in REGISTRY:
                raise KeyError(f"unknown rule DSL operator: {name!r}")
            # Validate against a no-op context; this only checks the operator
            # name resolves, not the runtime semantics (those are tested by
            # the engine tests).
        for value in spec.values():
            _validate_dsl(value)
    elif isinstance(spec, list):
        for item in spec:
            _validate_dsl(item)


def default_data_root() -> Path:
    """Return the repo's ``data/rules`` root.

    ``pack.py`` lives at ``<repo>/services/rules/src/fany_rules/pack.py``, so
    ``parents[4]`` is the repo root. Overridable via ``FANY_RULES_DATA_ROOT``.
    """
    import os

    env_root = os.environ.get("FANY_RULES_DATA_ROOT", "")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[4] / "data" / "rules"
