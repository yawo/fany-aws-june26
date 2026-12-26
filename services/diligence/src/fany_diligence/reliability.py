"""Reliability verdict ``recon-v1`` (DD Milestone 7).

Documented formula. Coverage is mapped detail records / detail records.
A material unmapped record is one whose absolute amount is at least 1% of
the total absolute detail amount.

- ``low``: zero detail records; any failed tie-out (including a missing
  expected period); a duplicate row/workbook, sign/scale/currency
  ambiguity, missing currency/scale, formula-without-cached-value or
  unsupported-format exception; or coverage < 0.80.
- ``high``: every applicable check passes (``not_assessed`` only where its
  inputs are absent), coverage >= 0.95, no material unmapped record and
  no exceptions.
- ``partial``: everything else.
- ``not_assessed``: reconciliation was not run at all (represented by the
  absence of an assessment upstream, never by a ``high`` verdict).

``low`` sets ``conditional=True`` with named reasons; downstream FDD
conclusions are capped and the missing/failed evidence is named.
"""

from __future__ import annotations

from decimal import Decimal

from fany_config.reconciliation import (
    RECONCILIATION_VERSION,
    AccountMapping,
    CheckStatus,
    MappingStatus,
    NormalizedRecord,
    ReconciliationAssessment,
    ReconciliationException,
    Reliability,
    RowType,
    TieOutCheck,
)

from fany_diligence.mapping import map_records, review_queue
from fany_diligence.tieouts import run_tieouts
from fany_diligence.workbook import WorkbookParseResult

_LOW_EXCEPTION_KINDS = {
    "duplicate_row",
    "duplicate_workbook",
    "sign_ambiguity",
    "ambiguous_number",
    "ambiguous_metadata",
    "missing_currency",
    "missing_scale",
    "invalid_currency",
    "invalid_scale",
    "scale_mismatch",
    "currency_mismatch",
    "formula_without_cached_value",
    "unsupported_format",
    "unreadable_workbook",
}


def build_assessment(
    records: list[NormalizedRecord],
    mappings: list[AccountMapping],
    checks: list[TieOutCheck],
    exceptions: list[ReconciliationException],
    *,
    missing_periods: list[str] | None = None,
) -> ReconciliationAssessment:
    detail = [r for r in records if r.row_type is RowType.DETAIL]
    detail_ids = {r.id for r in detail}
    mapped = [m for m in mappings if m.record_id in detail_ids and m.status is MappingStatus.MAPPED]
    coverage = len(mapped) / len(detail) if detail else 0.0
    total_abs = sum((abs(r.amount_decimal()) for r in detail), Decimal(0))
    queue = review_queue(records, mappings)
    material_unmapped = [
        m
        for m in queue
        if total_abs > 0
        and m.amount is not None
        and abs(Decimal(m.amount)) >= total_abs * Decimal("0.01")
    ]
    failed = [c for c in checks if c.status is CheckStatus.FAIL]
    reasons: list[str] = []
    if not detail:
        reasons.append("no normalized detail records")
    reasons.extend(f"tie-out failed: {c.check_id}" for c in failed)
    reasons.extend(f"missing expected period: {p}" for p in (missing_periods or []))
    low_exceptions = [e for e in exceptions if e.kind in _LOW_EXCEPTION_KINDS]
    reasons.extend(f"exception: {e.kind}" for e in low_exceptions)
    if detail and coverage < 0.80:
        reasons.append(f"mapping coverage {coverage:.2f} below 0.80")

    if reasons:
        reliability = Reliability.LOW
    elif (
        coverage >= 0.95
        and not material_unmapped
        and not exceptions
        and all(c.status is not CheckStatus.FAIL for c in checks)
        and any(c.status is CheckStatus.PASS for c in checks)
    ):
        reliability = Reliability.HIGH
    else:
        reliability = Reliability.PARTIAL
        if coverage < 0.95:
            reasons.append(f"mapping coverage {coverage:.2f} below 0.95")
        if material_unmapped:
            reasons.append(f"{len(material_unmapped)} material unmapped record(s)")
        reasons.extend(f"exception: {e.kind}" for e in exceptions)
        reasons.extend(
            f"check not assessed: {c.check_id}"
            for c in checks
            if c.status is CheckStatus.NOT_ASSESSED and c.exception and "unmapped" in c.exception
        )
    return ReconciliationAssessment(
        version=RECONCILIATION_VERSION,
        reliability=reliability,
        coverage=coverage,
        record_count=len(detail),
        mapped_count=len(mapped),
        records=records,
        mappings=mappings,
        checks=checks,
        review_queue=queue,
        exceptions=exceptions,
        missing_periods=missing_periods or [],
        conditional=reliability is Reliability.LOW,
        conditional_reasons=reasons if reliability is not Reliability.HIGH else [],
    )


def reconcile_records(
    records: list[NormalizedRecord],
    exceptions: list[ReconciliationException] | None = None,
    *,
    expected_periods: list[str] | None = None,
) -> ReconciliationAssessment:
    """Map, tie out and assess already-normalized records."""
    mappings = map_records(records)
    checks, missing = run_tieouts(records, mappings, expected_periods=expected_periods)
    return build_assessment(records, mappings, checks, exceptions or [], missing_periods=missing)


def reconcile_workbooks(
    results: list[WorkbookParseResult],
    *,
    expected_periods: list[str] | None = None,
) -> ReconciliationAssessment:
    """Assess parsed workbooks together.

    A repeated workbook SHA-256 is a duplicate-workbook exception and its
    records are excluded (first copy kept). Mixing declared currencies or
    scales across workbooks in one assessment is flagged for review rather
    than silently combined.
    """
    records: list[NormalizedRecord] = []
    exceptions: list[ReconciliationException] = []
    seen_hashes: set[str] = set()
    currencies: set[str] = set()
    scales: set[int] = set()
    for result in results:
        exceptions.extend(result.exceptions)
        if result.document_sha256 in seen_hashes:
            exceptions.append(
                ReconciliationException(
                    kind="duplicate_workbook",
                    message=(
                        f"workbook {result.filename!r} duplicates an earlier "
                        "SHA-256; its records are excluded"
                    ),
                )
            )
            continue
        seen_hashes.add(result.document_sha256)
        records.extend(result.records)
        if result.currency:
            currencies.add(result.currency)
        if result.scale is not None:
            scales.add(result.scale)
    if len(currencies) > 1:
        exceptions.append(
            ReconciliationException(
                kind="currency_mismatch",
                message=f"workbooks declare multiple currencies: {sorted(currencies)}",
            )
        )
    if len(scales) > 1:
        exceptions.append(
            ReconciliationException(
                kind="scale_mismatch",
                message=f"workbooks declare multiple scales: {sorted(scales)}",
            )
        )
    return reconcile_records(records, exceptions, expected_periods=expected_periods)


__all__ = ["build_assessment", "reconcile_records", "reconcile_workbooks"]
