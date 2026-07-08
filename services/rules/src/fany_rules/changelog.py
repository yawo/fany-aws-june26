"""Client-facing rules changelog (AGENTS_29 — Moat 2 transparency).

The feedback loop only feels *collaborative* (rather than extractive) if the
client sees their own fingerprints on the engine: *"rules engine v1.4 — updated
from 23 practitioner validations, 4 from your fund."* The data already exists in
the append-only :class:`FeedbackRecord` log; this is the pure aggregation that
turns it into a changelog, org-scoped by the caller's own deal ids (the same
scoping seam the dashboard uses via ``X-Deal-Ids``).
"""

from __future__ import annotations

from typing import Any

from fany_rules.rule import FeedbackRecord

# Decisions that actually moved the engine (a staged version bump), vs a plain
# "accepted" acknowledgement. Both count as validations; only these are updates.
_ENGINE_CHANGING = {"rejected", "modified"}


def rule_changelog(
    records: list[FeedbackRecord],
    *,
    release_version: str | None,
    own_deal_ids: set[str],
    limit: int = 20,
) -> dict[str, Any]:
    """Summarise practitioner feedback into a client changelog.

    ``own_deal_ids`` are the requesting org's deals; feedback on any of them is
    attributed to "your fund". A record with no ``deal_id`` (internal curation)
    is never attributed to a client.
    """
    total = len(records)
    yours = sum(1 for r in records if r.deal_id and r.deal_id in own_deal_ids)
    updates = [r for r in records if r.decision in _ENGINE_CHANGING]
    entries = [
        {
            "rule_id": r.rule_id,
            "decision": r.decision,
            "new_rule_version": r.new_rule_version,
            "ts": r.ts,
            "yours": bool(r.deal_id and r.deal_id in own_deal_ids),
        }
        for r in sorted(updates, key=lambda r: r.ts, reverse=True)[:limit]
    ]
    return {
        "release_version": release_version,
        "total_validations": total,
        "your_validations": yours,
        "engine_updates": len(updates),
        "entries": entries,
    }


__all__ = ["rule_changelog"]
