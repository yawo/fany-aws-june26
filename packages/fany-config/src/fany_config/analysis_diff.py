"""Analysis diff engine (AGENTS_23 — "Living Deal").

No data room is ever complete. When new documents land, the partner does not
want a fresh 40-page report; they want a one-line delta: *"Adjusted EBITDA moved
from EUR 14.2M to EUR 12.9M. Cause: new lease schedule triggered CFI-LEASE-04.
Two new flags. One prior flag resolved by disclosure."*

This is a pure function over two :class:`AdjustedFinancials` snapshots — the
structured basis for both ``GET /deals/{id}/diff`` and the delta-memo PDF.
Identity keys ignore the amount so a moved number reads as *changed*, not as a
remove + add.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from fany_config.adjusted_financials import AdjustedFinancials, AdjustmentLine, FlagLine


class MetricDelta(BaseModel):
    """Movement of one headline metric between versions."""

    name: str
    from_value: float | None = None
    to_value: float | None = None
    delta: float | None = Field(
        default=None, description="to_value - from_value when both are present."
    )


class AdjustmentChange(BaseModel):
    """An adjustment whose amount/rationale moved between versions."""

    line_item_ulid: str
    rule_id: str | None = None
    agent_name: str | None = None
    from_delta: float
    to_delta: float
    from_rationale: str
    to_rationale: str


class DiligenceFindingChange(BaseModel):
    """A finding whose review status moved between versions (DD M8)."""

    finding_id: str
    title: str
    from_status: str | None = None
    to_status: str | None = None
    reviewer: str | None = None


class AnalysisDiff(BaseModel):
    """Structured diff between two analysis versions of the same deal."""

    deal_id: str
    from_version: int
    to_version: int
    adjustments_added: list[AdjustmentLine] = Field(default_factory=list)
    adjustments_removed: list[AdjustmentLine] = Field(default_factory=list)
    adjustments_changed: list[AdjustmentChange] = Field(default_factory=list)
    flags_opened: list[FlagLine] = Field(default_factory=list)
    flags_closed: list[FlagLine] = Field(default_factory=list)
    metric_deltas: list[MetricDelta] = Field(default_factory=list)
    # DD M8: reviewed-state movement; empty for legacy version pairs.
    diligence_finding_changes: list[DiligenceFindingChange] = Field(default_factory=list)
    diligence_conclusion_from: str | None = None
    diligence_conclusion_to: str | None = None
    diligence_reliability_from: str | None = None
    diligence_reliability_to: str | None = None


def _adj_key(a: AdjustmentLine) -> tuple[str | None, str, str | None]:
    """Identity ignoring the amount, so a moved number reads as changed."""
    return (a.agent_name, a.line_item_ulid, a.rule_id)


def _key_map(adjustments: list[AdjustmentLine]) -> dict[tuple[object, ...], AdjustmentLine]:
    """Index adjustments by identity, disambiguating collisions so none is lost.

    A single version can legitimately hold two adjustments on the same
    (agent, line, rule) that differ only in rationale (finalise dedupes on
    rationale too). A plain ``{_adj_key(a): a}`` would silently drop one; here
    a collision gets an index suffix, so both survive (they read as add/remove
    rather than vanishing) while unique keys still pair cleanly across versions.
    """
    out: dict[tuple[object, ...], AdjustmentLine] = {}
    for a in adjustments:
        base = _adj_key(a)
        key: tuple[object, ...] = base
        i = 1
        while key in out:
            key = (*base, i)
            i += 1
        out[key] = a
    return out


def _metric_delta(name: str, before: float | None, after: float | None) -> MetricDelta:
    delta = after - before if before is not None and after is not None else None
    return MetricDelta(name=name, from_value=before, to_value=after, delta=delta)


def _diligence_diff(before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
    """Finding review-status movement between diligence snapshots (M8)."""
    if before is None and after is None:
        return {}

    def _findings(result: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
        rows = (result or {}).get("findings") or []
        return {str(r["id"]): r for r in rows if isinstance(r, dict) and r.get("id")}

    def _reliability(result: dict[str, Any] | None) -> str | None:
        recon = (result or {}).get("reconciliation_assessment") or {}
        value = recon.get("reliability") if isinstance(recon, dict) else None
        return str(value) if value else None

    before_map, after_map = _findings(before), _findings(after)
    changes = []
    for finding_id in sorted(set(before_map) | set(after_map)):
        old, new = before_map.get(finding_id), after_map.get(finding_id)
        old_status = str(old["status"]) if old and old.get("status") else None
        new_status = str(new["status"]) if new and new.get("status") else None
        if old_status == new_status:
            continue
        changes.append(
            DiligenceFindingChange(
                finding_id=finding_id,
                title=str((new or old or {}).get("title") or ""),
                from_status=old_status,
                to_status=new_status,
                reviewer=(new or {}).get("reviewer"),
            )
        )
    return {
        "diligence_finding_changes": changes,
        "diligence_conclusion_from": (before or {}).get("conclusion_status"),
        "diligence_conclusion_to": (after or {}).get("conclusion_status"),
        "diligence_reliability_from": _reliability(before),
        "diligence_reliability_to": _reliability(after),
    }


def diff_analyses(
    before: AdjustedFinancials,
    after: AdjustedFinancials,
    *,
    from_version: int,
    to_version: int,
    before_diligence: dict[str, Any] | None = None,
    after_diligence: dict[str, Any] | None = None,
) -> AnalysisDiff:
    """Compute the structured delta between two analysis snapshots."""
    before_adj = _key_map(before.adjustments)
    after_adj = _key_map(after.adjustments)

    added = [a for k, a in after_adj.items() if k not in before_adj]
    removed = [a for k, a in before_adj.items() if k not in after_adj]
    changed: list[AdjustmentChange] = []
    for key, a2 in after_adj.items():
        a1 = before_adj.get(key)
        if a1 is None:
            continue
        if a1.delta_amount != a2.delta_amount or a1.rationale != a2.rationale:
            changed.append(
                AdjustmentChange(
                    line_item_ulid=a2.line_item_ulid,
                    rule_id=a2.rule_id,
                    agent_name=a2.agent_name,
                    from_delta=a1.delta_amount,
                    to_delta=a2.delta_amount,
                    from_rationale=a1.rationale,
                    to_rationale=a2.rationale,
                )
            )

    before_flags = {f.dedupe_key(): f for f in before.flags}
    after_flags = {f.dedupe_key(): f for f in after.flags}
    flags_opened = [f for k, f in after_flags.items() if k not in before_flags]
    flags_closed = [f for k, f in before_flags.items() if k not in after_flags]

    metrics = [
        _metric_delta("adjusted_ebitda", before.adjusted.ebitda, after.adjusted.ebitda),
        _metric_delta("adjusted_revenue", before.adjusted.revenue, after.adjusted.revenue),
        _metric_delta("reported_ebitda", before.reported.ebitda, after.reported.ebitda),
        _metric_delta("confidence", before.confidence, after.confidence),
    ]

    return AnalysisDiff(
        deal_id=after.deal_id,
        from_version=from_version,
        to_version=to_version,
        adjustments_added=added,
        adjustments_removed=removed,
        adjustments_changed=changed,
        flags_opened=flags_opened,
        flags_closed=flags_closed,
        metric_deltas=metrics,
        **_diligence_diff(before_diligence, after_diligence),
    )


__all__ = [
    "AdjustmentChange",
    "AnalysisDiff",
    "DiligenceFindingChange",
    "MetricDelta",
    "diff_analyses",
]
