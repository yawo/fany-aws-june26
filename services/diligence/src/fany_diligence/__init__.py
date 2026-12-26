"""Deterministic reconciliation library (DD Milestone 7).

Library-only package: workbook parsing, account mapping, tie-outs and the
``recon-v1`` reliability verdict. No HTTP service is mounted from here;
ingestion owns extraction artifacts/provenance and agents own
orchestration/gating.
"""

from fany_diligence.mapping import map_record, map_records, review_queue
from fany_diligence.reliability import (
    build_assessment,
    reconcile_records,
    reconcile_workbooks,
)
from fany_diligence.tieouts import run_tieouts
from fany_diligence.workbook import WorkbookParseResult, parse_workbook

__all__ = [
    "WorkbookParseResult",
    "build_assessment",
    "map_record",
    "map_records",
    "parse_workbook",
    "reconcile_records",
    "reconcile_workbooks",
    "review_queue",
    "run_tieouts",
]
