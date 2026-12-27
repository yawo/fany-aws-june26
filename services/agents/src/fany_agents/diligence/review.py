"""DD Milestone 5 — finding review mutation (pure, deterministic).

Only review fields may change: ``status``, ``reviewer_note``, ``reviewer``
(plus ``reviewed_at``/``updated_at`` stamps), with one F2 consequence: a
reviewer-disputed finding caps ``conclusion_status`` at ``partial`` and
emits a deterministic open item (mirroring the M7 low-reliability cap);
leaving disputed closes that item but never restores ``supported`` —
only a rerun re-derives the conclusion. Generated facts — amount,
currency, source refs, rationale, price destination — are immutable through
review; the whole result is re-validated through the shared contract before
it is persisted, so an invalid state (e.g. accepted without source refs)
can never be written.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fany_config import DiligenceResult, FindingStatus
from fany_config.diligence import ConclusionStatus, OpenItem, OpenItemStatus
from fany_config.ids import deterministic_id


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
    review_unchanged = (
        finding.status is status
        and effective_note == finding.reviewer_note
        and finding.reviewer == reviewer
    )
    disputed_item_id = deterministic_id(run_id, "open", "disputed_finding", finding_id)
    existing_item = next(
        (item for item in result.open_items if str(item.id) == disputed_item_id), None
    )
    # F2 remediation also reaches legacy payloads disputed before the cap
    # existed: an idempotent re-submission still caps + emits the item.
    needs_cap = status is FindingStatus.DISPUTED and (
        result.conclusion_status is ConclusionStatus.SUPPORTED
        or existing_item is None
        or existing_item.status is OpenItemStatus.CLOSED
    )
    needs_close = (
        status is not FindingStatus.DISPUTED
        and existing_item is not None
        and existing_item.status is not OpenItemStatus.CLOSED
    )
    if review_unchanged and not needs_cap and not needs_close:
        return result_payload, finding.model_dump(mode="json"), previous_status, False

    if review_unchanged:
        updated = finding
    else:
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
        # Re-validate the finding (accepted needs rationale/note + source
        # refs) before anything is persisted.
        updated = type(finding).model_validate(updated.model_dump(mode="json"))

    conclusion = result.conclusion_status
    open_items = list(result.open_items)
    if status is FindingStatus.DISPUTED:
        if conclusion is ConclusionStatus.SUPPORTED:
            conclusion = ConclusionStatus.PARTIAL
        item = OpenItem(
            id=disputed_item_id,
            title=f"Resolve disputed finding: {updated.title}",
            why_it_matters=(
                "A reviewer-disputed finding caps the conclusion at partial "
                "until the dispute is resolved and the run is re-derived"
            ),
            owner=reviewer,
            blocking_workstreams=[updated.workstream],
            status=OpenItemStatus.OPEN,
            related_finding_ids=[finding_id],
        )
        open_items = [item if str(i.id) == disputed_item_id else i for i in open_items]
        if existing_item is None:
            open_items.append(item)
    elif needs_close:
        open_items = [
            i.model_copy(update={"status": OpenItemStatus.CLOSED})
            if str(i.id) == disputed_item_id
            else i
            for i in open_items
        ]
        # Conclusion is deliberately not restored to supported here: other
        # caps (reliability, evidence coverage) may still apply and only a
        # rerun re-derives it. Partial is the conservative state.

    new_result = result.model_copy(
        update={
            "findings": [updated if str(f.id) == finding_id else f for f in result.findings],
            "open_items": open_items,
            "conclusion_status": conclusion,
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
