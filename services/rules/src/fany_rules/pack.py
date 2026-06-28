"""Rule pack loader (AGENTS_04).

Loads YAML rule manifests from ``data/rules/<pack>/`` and validates each one
against the ``Rule`` schema + the frozen operator vocabulary (a manifest with
an unknown operator is refused at load time so a release can never include a
rule the engine cannot evaluate).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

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


def load_pack(pack_dir: str | Path) -> list[Rule]:
    """Load every ``*.yml`` rule manifest under ``pack_dir``.

    Returns the rules sorted by ``(id, version)`` for deterministic loading.
    Raises if any manifest fails validation (a release can never include an
    invalid rule).
    """
    root = Path(pack_dir)
    if not root.is_dir():
        return []
    rules: list[Rule] = []
    for path in sorted(root.glob("*.yml")):
        rules.append(load_manifest(path))
    rules.sort(key=lambda r: (r.id, r.version))
    return rules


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
