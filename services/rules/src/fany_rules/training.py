"""Training-data export (AGENTS_04 — future Unsloth SFT).

Design documented in ``docs/training_data_export.md``. Gated behind
``TRAINING_EXPORT_ENABLED=false`` until month 18; the endpoint returns 503 with
a pointer to that doc when disabled.

Each exported record is one rule firing: input = graph slice + rule context,
output = the adjustment/flag decision + rationale, plus the AGENTS_08
practitioner verdict when present. Sorted deterministically
(``rule_id, rule_version, deal_id``) so re-exporting the same audit trail is
byte-identical.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from typing import Any

from fany_rules.rule import Adjustment, Flag, Rule

log = logging.getLogger("fany_rules.training")


def export_enabled() -> bool:
    """Return True when the training export feature flag is on."""
    return os.environ.get("TRAINING_EXPORT_ENABLED", "false").lower() in {"1", "true", "yes"}


def _to_training_record(
    *,
    rule: Rule,
    graph_slice: dict[str, Any],
    adjustment: Adjustment | None = None,
    flag: Flag | None = None,
    feedback: dict[str, Any] | None = None,
    deal_id: str,
) -> dict[str, Any]:
    if adjustment is not None:
        output: dict[str, Any] = {
            "kind": "adjustment",
            "line_item_ulid": adjustment.line_item_ulid,
            "delta_amount": adjustment.delta_amount,
            "rationale": adjustment.rationale,
            "confidence": adjustment.confidence,
            "ifrs_ref": adjustment.ifrs_ref,
            "source_refs": list(adjustment.source_refs),
        }
    else:
        assert flag is not None
        output = {
            "kind": "flag",
            "target_ulid": flag.target_ulid,
            "category": flag.category,
            "materiality": flag.materiality,
            "rationale": rule.rationale,
            "confidence": flag.confidence,
            "recommended_verification": flag.recommended_verification,
            "source_refs": list(flag.source_refs),
        }
    return {
        "rule_id": rule.id,
        "rule_version": rule.version,
        "deal_id": deal_id,
        "input": {
            "graph_slice": {
                "nodes": list(graph_slice.get("nodes", [])),
                "edges": list(graph_slice.get("edges", [])),
            },
            "rule_context": {
                "name": rule.name,
                "ifrs_ref": rule.ifrs_ref,
                "cfi_ref": rule.cfi_ref,
                "condition": rule.condition,
                "action": rule.action.model_dump(mode="json"),
            },
        },
        "output": output,
        "feedback": feedback or {},
    }


def build_training_records(
    *,
    rules_by_key: dict[tuple[str, str], Rule],
    graph_slice: dict[str, Any],
    adjustments: Iterable[Adjustment],
    flags: Iterable[Flag],
    feedback: dict[tuple[str, str], dict[str, Any]] | None = None,
    deal_id: str,
) -> list[dict[str, Any]]:
    """Convert one run's adjustments/flags into SFT-shaped records.

    Used by ``POST /rules/export-training``. Deterministic: records are sorted
    by ``(rule_id, rule_version, deal_id)`` before emission.
    """
    feedback = feedback or {}

    def misread(key: tuple[str, str]) -> bool:
        # REVIEW_OPUS_OCT H3: a firing rejected because the input was
        # misextracted teaches the model nothing about the judgment.
        return (feedback.get(key) or {}).get("rejection_reason") == "extraction_error"

    records: list[dict[str, Any]] = []
    for adj in adjustments:
        rule = rules_by_key.get((adj.rule_id, adj.rule_version))
        if rule is None or misread((adj.rule_id, adj.rule_version)):
            continue
        records.append(
            _to_training_record(
                rule=rule,
                graph_slice=graph_slice,
                adjustment=adj,
                feedback=feedback.get((adj.rule_id, adj.rule_version)),
                deal_id=deal_id,
            )
        )
    for flag in flags:
        rule = rules_by_key.get((flag.rule_id, flag.rule_version))
        if rule is None or misread((flag.rule_id, flag.rule_version)):
            continue
        records.append(
            _to_training_record(
                rule=rule,
                graph_slice=graph_slice,
                flag=flag,
                feedback=feedback.get((flag.rule_id, flag.rule_version)),
                deal_id=deal_id,
            )
        )
    records.sort(key=lambda r: (r["rule_id"], r["rule_version"], r["deal_id"]))
    return records


def to_jsonl(records: list[dict[str, Any]]) -> str:
    """Serialise training records to a deterministic JSONL string."""
    return "\n".join(json.dumps(r, sort_keys=True) for r in records) + ("\n" if records else "")
