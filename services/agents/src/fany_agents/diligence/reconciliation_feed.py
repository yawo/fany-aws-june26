"""Production reconciliation feed (M7 wiring).

Turns the ingestion extraction payloads of a deal's workbook documents into
the deterministic :class:`ReconciliationAssessment` consumed by
:func:`fany_agents.diligence.runner.execute_diligence`.

Ownership stays where M7 put it: ingestion owns extraction artifacts and
provenance (the additive ``reconciliation`` key on the extraction payload),
``fany_diligence`` owns mapping/tie-outs/reliability, agents only wires the
two together at run time.

Fail-closed rules:

- No workbook payloads at all -> ``None`` (not assessed, legacy behaviour;
  never a guessed ``high``).
- A workbook document whose extraction is missing/pending, or a malformed
  reconciliation payload, becomes an explicit exception and its records are
  excluded — reliability drops instead of silently ignoring the evidence.
- Superseded documents are excluded by the caller (loader), so a replaced
  workbook never double-counts against its successor.
- Records are stamped with the owning document ULID so findings cite the
  uploaded document + sheet/cell.
"""

from __future__ import annotations

import re
from typing import Any

from fany_config.reconciliation import (
    NormalizedRecord,
    ReconciliationAssessment,
    ReconciliationException,
)
from fany_diligence.reliability import reconcile_workbooks
from fany_diligence.workbook import WorkbookParseResult
from pydantic import ValidationError

WORKBOOK_SUFFIXES = (".xlsx", ".xls", ".xlsm")
_MONTH_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def is_workbook_filename(filename: str) -> bool:
    return filename.lower().endswith(WORKBOOK_SUFFIXES)


def expected_month_periods(periods: list[str] | None) -> list[str]:
    """Only ``YYYY-MM`` context periods can gate monthly tie-outs.

    Diligence context periods are free-form labels (``FY2024``,
    ``LTM2025-09``); feeding those to the monthly missing-period check
    would fabricate failures, so non-month labels are ignored here and
    remain a readiness concern (M6), not a reconciliation one.
    """
    return [p for p in (periods or []) if _MONTH_PERIOD_RE.match(p)]


def _parse_result(
    *,
    document_id: str,
    filename: str,
    payload: dict[str, Any] | None,
    entity_name: str | None = None,
) -> WorkbookParseResult | None:
    """One document's extraction payload -> parse result (``None`` = not a
    workbook payload, e.g. a PDF extraction)."""
    if payload is None:
        # Workbook uploaded but extraction not available yet: attempted
        # reconciliation with missing evidence, never silently skipped.
        return WorkbookParseResult(
            document_sha256="0" * 64,
            filename=filename,
            exceptions=[
                ReconciliationException(
                    kind="extraction_pending",
                    message=(
                        f"workbook {filename!r} has no extraction payload yet; "
                        "its records are excluded from reconciliation"
                    ),
                )
            ],
            supported_format=is_workbook_filename(filename),
        )
    recon = payload.get("reconciliation")
    if not isinstance(recon, dict):
        return None
    try:
        # F4: stamp the inventory entity_name on records that carry no
        # declared entity; a workbook-declared entity is never overwritten.
        records = [
            NormalizedRecord.model_validate(
                {
                    **raw,
                    "document_id": document_id,
                    "entity": raw.get("entity") or entity_name,
                }
            )
            if isinstance(raw, dict)
            else NormalizedRecord.model_validate(raw)
            for raw in recon.get("records", [])
        ]
        exceptions = [
            ReconciliationException.model_validate(raw) for raw in recon.get("exceptions", [])
        ]
        sha = str(recon.get("document_sha256") or "")
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("reconciliation payload has no valid document_sha256")
        scale = recon.get("scale")
        return WorkbookParseResult(
            document_sha256=sha,
            filename=filename,
            records=records,
            exceptions=exceptions,
            currency=recon.get("currency") or None,
            entity=recon.get("entity") or entity_name,
            scale=int(scale) if scale is not None else None,
            supported_format=bool(recon.get("supported_format", True)),
        )
    except (ValidationError, ValueError, TypeError) as exc:
        return WorkbookParseResult(
            document_sha256="0" * 64,
            filename=filename,
            exceptions=[
                ReconciliationException(
                    kind="unreadable_workbook",
                    message=(
                        f"stored reconciliation payload for {filename!r} is "
                        f"malformed and excluded: {exc}"
                    ),
                )
            ],
            supported_format=False,
        )


def build_reconciliation(
    documents: list[dict[str, Any]],
    *,
    expected_periods: list[str] | None = None,
) -> ReconciliationAssessment | None:
    """Assess a deal's workbook extraction payloads together.

    ``documents`` items: ``{document_id, filename, extraction, entity_name?}`` where
    ``extraction`` is the ingestion extraction payload dict, or ``None``
    when a workbook document has no extraction yet. Non-workbook payloads
    (no ``reconciliation`` key) are ignored. Returns ``None`` when the deal
    has no workbook evidence at all (not assessed).
    """
    results: list[WorkbookParseResult] = []
    for doc in documents:
        filename = str(doc.get("filename") or "")
        payload = doc.get("extraction")
        if payload is None and not is_workbook_filename(filename):
            continue
        result = _parse_result(
            document_id=str(doc.get("document_id") or ""),
            filename=filename,
            payload=payload if isinstance(payload, dict) else None,
            entity_name=(str(doc["entity_name"]) if doc.get("entity_name") else None),
        )
        if result is not None:
            results.append(result)
    if not results:
        return None
    return reconcile_workbooks(results, expected_periods=expected_month_periods(expected_periods))


def unavailable_assessment(reason: str) -> ReconciliationAssessment:
    """Fail-closed verdict when the configured feed cannot be read.

    Distinct from "no workbooks" (not assessed): the production feed was
    configured but failed, so downstream claims are conditional (low)
    rather than silently un-gated.
    """
    return reconcile_workbooks(
        [
            WorkbookParseResult(
                document_sha256="0" * 64,
                filename="",
                exceptions=[
                    ReconciliationException(
                        kind="unreadable_workbook",
                        message=f"reconciliation feed unavailable: {reason}",
                    )
                ],
                supported_format=False,
            )
        ]
    )


__all__ = [
    "WORKBOOK_SUFFIXES",
    "build_reconciliation",
    "expected_month_periods",
    "is_workbook_filename",
    "unavailable_assessment",
]
