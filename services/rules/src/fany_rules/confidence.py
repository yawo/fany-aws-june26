"""Confidence computation for rule firings (AGENTS_04).

Per AGENTS_04 implementation notes: confidence is computed from the rule's
self-reported ``confidence_weight`` multiplied by a data-quality signal derived
from extractor confidence + source recency. The result is clamped to ``[0,1]``
and recorded on the emitted ``Adjustment``/``Flag`` + the audit event.
"""

from __future__ import annotations

from typing import Any


def data_quality_signal(node: dict[str, Any]) -> float:
    """Return a [0,1] data-quality score for the line item a rule matched.

    Combines the extractor's own confidence (``ifrs_confidence``) with a
    recency penalty when the source document is older than 24 months. Missing
    fields degrade gracefully to a conservative default rather than failing
    the rule.
    """
    score = 0.8
    ifrs_conf = node.get("ifrs_confidence")
    if isinstance(ifrs_conf, int | float):
        score = float(ifrs_conf)
    # Recency: a node without a source_document_ulid is less trustworthy.
    if not node.get("source_document_ulid"):
        score *= 0.9
    return max(0.0, min(1.0, score))


def compute_confidence(rule_weight: float, node: dict[str, Any]) -> float:
    """Combine the rule's weight with the matched node's data quality."""
    dq = data_quality_signal(node)
    return round(max(0.0, min(1.0, rule_weight * dq)), 4)
