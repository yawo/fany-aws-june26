"""DD Milestone 5 — finding review mutation (pure, deterministic).

Only review fields may change: ``status``, ``reviewer_note``, ``reviewer``
(plus ``reviewed_at``/``updated_at`` stamps). Generated facts — amount,
currency, source refs, rationale, price destination — are immutable through
review; the whole result is re-validated through the shared contract before
it is persisted, so an invalid state (e.g. accepted without source refs)
can never be written.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fany_config import DiligenceResult, FindingStatus


class FindingNotFoundError(LookupError):
    """Run has no diligence result, or the finding is not in it."""


def apply_finding_review(
    result_payload: dict[str, Any] | None,
    *,
    deal_id: str,
    run_id: str,
    finding_id: str,
    status: FindingStatus,
    reviewer: str,
    reviewer_note: str | None = None,
    note_provided: bool = False,
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any], str, bool]:
    """Apply one review decision to a persisted diligence result payload.

    Returns ``(new_payload, finding_dict, previous_status, changed)``.
    ``note_provided=False`` keeps the existing note; explicit ``None``
    clears it. A duplicate submission (same status, effective note and
    reviewer) is idempotent: ``changed=False`` and stamps are untouched.
    Raises :class:`FindingNotFoundError` for missing result/finding and
    ``ValueError`` (via contract validation) for an invalid end state.
    """
    if not result_payload:
        raise FindingNotFoundError(f"run {run_id!r} has no diligence result")
    result = DiligenceResult.model_validate(result_payload)
    finding = next((f for f in result.findings if str(f.id) == finding_id), None)
    if finding is None or finding.deal_id != deal_id or finding.run_id != run_id:
        raise FindingNotFoundError(f"finding {finding_id!r} not found for deal/run")

    previous_status = finding.status.value
    effective_note = reviewer_note if note_provided else finding.reviewer_note
    if (
        finding.status is status
        and effective_note == finding.reviewer_note
        and finding.reviewer == reviewer
    ):
        return result_payload, finding.model_dump(mode="json"), previous_status, False

    stamp = now or datetime.now(UTC)
    updated = finding.model_copy(
        update={
            "status": status,
            "reviewer_note": effective_note,
            "reviewer": reviewer,
            "reviewed_at": stamp,
            "updated_at": stamp,
        }
    )
    # Re-validate the finding (accepted needs rationale/note + source refs)
    # and the whole envelope before anything is persisted.
    updated = type(finding).model_validate(updated.model_dump(mode="json"))
    new_result = result.model_copy(
        update={
            "findings": [updated if str(f.id) == finding_id else f for f in result.findings]
        }
    )
    new_result = DiligenceResult.model_validate(new_result.model_dump(mode="json"))
    return (
        new_result.model_dump(mode="json"),
        updated.model_dump(mode="json"),
        previous_status,
        True,
    )


__all__ = ["FindingNotFoundError", "apply_finding_review"]
