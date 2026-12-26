"""Data-room inventory readiness assessor (DD Milestone 6).

Pure and deterministic: reads document + checklist rows and reports
coverage by required document
group, unknown classifications, missing reporting periods, lifecycle counts
and actionable open items. No account balances are inferred here and unknown
metadata stays unknown — a document with no ``reporting_period`` does not
satisfy an expected period, it leaves a gap.

Templates are keyed by engagement type (``financial_dd`` / ``full_dd``,
mirroring ``fany_config.diligence.DiligenceWorkflow``). Checklist rows marked
``not_applicable`` exclude their group; superseded documents are excluded
from coverage but listed. ``reconciled`` is reported as a count, never
required for readiness (that gate is Milestone 7's reliability verdict).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from fany_config.diligence import OpenItem, OpenItemStatus, WorkstreamId
from fany_config.ids import deterministic_id

from fany_ingestion.classifier import CONFIDENCE_THRESHOLD
from fany_ingestion.models import (
    DOCUMENT_LIFECYCLE_STATUSES,
    Document,
    DocumentChecklist,
)


class GroupSpec:
    """One required document group in a readiness template."""

    __slots__ = ("group", "kinds", "period_required")

    def __init__(self, group: str, *, period_required: bool = False) -> None:
        self.group = group
        self.kinds = (group,)
        self.period_required = period_required


#: Required groups per engagement template. ``full_dd`` adds the auditor's
#: management letter and covenant compliance on top of the financial core.
READINESS_TEMPLATES: dict[str, tuple[GroupSpec, ...]] = {
    "financial_dd": (
        GroupSpec("annual_report", period_required=True),
        GroupSpec("audit_opinion", period_required=True),
        GroupSpec("interim"),
    ),
    "full_dd": (
        GroupSpec("annual_report", period_required=True),
        GroupSpec("audit_opinion", period_required=True),
        GroupSpec("interim"),
        GroupSpec("management_letter"),
        GroupSpec("covenant_compliance"),
    ),
}

DEFAULT_TEMPLATE = "financial_dd"


def _template(name: str) -> tuple[GroupSpec, ...]:
    try:
        return READINESS_TEMPLATES[name]
    except KeyError:
        raise ValueError(
            f"unknown readiness template {name!r}; expected one of "
            f"{sorted(READINESS_TEMPLATES)}"
        ) from None


def _is_unknown(doc: Document) -> bool:
    """Classification a reviewer still has to resolve.

    A reviewer correction settles it even when the classifier said ``other``;
    otherwise ``other`` or sub-threshold confidence means unknown.
    """
    if doc.corrected_kind:
        return False
    if doc.effective_kind == "other":
        return True
    conf = doc.classification_confidence
    return conf is None or conf < CONFIDENCE_THRESHOLD


def _analyse(
    documents: Sequence[Document],
    checklist: Sequence[DocumentChecklist],
    *,
    template: str,
    periods: Sequence[str],
) -> dict[str, Any]:
    specs = _template(template)
    expected_periods = list(dict.fromkeys(p.strip() for p in periods if p and p.strip()))
    checklist_by_kind = {row.kind: row for row in checklist}
    live = [d for d in documents if d.superseded_by_ulid is None]
    superseded = [d for d in documents if d.superseded_by_ulid is not None]

    groups: list[dict[str, Any]] = []
    missing_periods: list[dict[str, Any]] = []
    for spec in specs:
        rows = [checklist_by_kind[k] for k in spec.kinds if k in checklist_by_kind]
        not_applicable = bool(rows) and all(r.status == "not_applicable" for r in rows)
        docs = [d for d in live if d.effective_kind in spec.kinds]
        if not_applicable:
            status = "not_applicable"
        elif docs:
            status = "present"
        else:
            status = "missing"
        groups.append(
            {
                "group": spec.group,
                "kinds": list(spec.kinds),
                "status": status,
                "checklist_status": rows[0].status if rows else None,
                "document_ulids": [d.ulid for d in docs],
                "period_required": spec.period_required,
            }
        )
        if spec.period_required and not not_applicable:
            for period in expected_periods:
                if any(d.reporting_period == period for d in docs):
                    continue
                # A document of the right kind with unknown period is a gap
                # of a different shape: it may cover the period once labelled.
                reason = (
                    "unknown_reporting_period"
                    if any(d.reporting_period is None for d in docs)
                    else "missing_document"
                )
                missing_periods.append(
                    {"group": spec.group, "kind": spec.group, "period": period, "reason": reason}
                )

    unknown = [
        {
            "document_ulid": d.ulid,
            "filename": d.filename,
            "kind": d.kind,
            "effective_kind": d.effective_kind,
            "classification_confidence": d.classification_confidence,
            "lifecycle_status": d.lifecycle_status,
        }
        for d in live
        if _is_unknown(d)
    ]

    lifecycle_counts = {status: 0 for status in DOCUMENT_LIFECYCLE_STATUSES}
    for doc in documents:
        status = doc.lifecycle_status
        if status in lifecycle_counts:
            lifecycle_counts[status] += 1

    missing_groups = [g for g in groups if g["status"] == "missing"]
    if missing_groups or missing_periods:
        verdict = "blocked"
    elif unknown or lifecycle_counts["review_required"] or lifecycle_counts["failed"]:
        verdict = "partial"
    else:
        verdict = "ready"

    return {
        "readiness": verdict,
        "template": template,
        "periods": expected_periods,
        "groups": groups,
        "unknown_classifications": unknown,
        "missing_periods": missing_periods,
        "lifecycle_counts": lifecycle_counts,
        "superseded": [
            {
                "document_ulid": d.ulid,
                "superseded_by_ulid": d.superseded_by_ulid,
                "effective_kind": d.effective_kind,
            }
            for d in superseded
        ],
        "counts": {
            "documents": len(documents),
            "superseded": len(superseded),
            "missing_groups": len(missing_groups),
            "missing_periods": len(missing_periods),
            "unknown_classifications": len(unknown),
            "review_required": lifecycle_counts["review_required"],
            "failed": lifecycle_counts["failed"],
            "reconciled": lifecycle_counts["reconciled"],
        },
    }


def build_open_items(
    documents: Sequence[Document],
    checklist: Sequence[DocumentChecklist],
    *,
    template: str = DEFAULT_TEMPLATE,
    periods: Sequence[str] = (),
    deal_id: str | None = None,
) -> list[dict[str, Any]]:
    """Actionable ``OpenItem`` dicts for missing/uncertain files (DD M6).

    IDs are deterministic (deal + gap identity), so re-running readiness or
    the request list never duplicates an item. Checklist gaps for kinds the
    template does not cover still produce items, so the request list and the
    open items cannot disagree about a declared expectation.
    """
    analysis = _analyse(documents, checklist, template=template, periods=periods)
    scope = deal_id or next((d.deal_id for d in documents if d.deal_id), None) or "unknown-deal"
    checklist_by_kind = {row.kind: row for row in checklist}
    items: dict[str, OpenItem] = {}

    def add(item: OpenItem) -> None:
        items.setdefault(item.id, item)

    for group in analysis["groups"]:
        if group["status"] != "missing":
            continue
        kind = group["group"]
        row = checklist_by_kind.get(kind)
        add(
            OpenItem(
                id=deterministic_id(scope, "open", "missing_document", kind),
                title=f"Missing {kind} document",
                why_it_matters=(
                    f"No {kind} document in the data room; the {template} " "template requires one."
                ),
                blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
                status=(
                    OpenItemStatus.REQUESTED
                    if row is not None and row.status == "requested"
                    else OpenItemStatus.OPEN
                ),
            )
        )

    for gap in analysis["missing_periods"]:
        add(
            OpenItem(
                id=deterministic_id(scope, "open", "missing_period", gap["kind"], gap["period"]),
                title=f"Missing {gap['kind']} for {gap['period']}",
                why_it_matters=(
                    "No non-superseded document of this kind carries reporting "
                    f"period {gap['period']} ({gap['reason']})."
                ),
                blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
                status=OpenItemStatus.OPEN,
            )
        )

    unknown_ulids = {entry["document_ulid"] for entry in analysis["unknown_classifications"]}
    for entry in analysis["unknown_classifications"]:
        add(
            OpenItem(
                id=deterministic_id(
                    scope, "open", "unknown_classification", entry["document_ulid"]
                ),
                title=f"Classify document {entry['document_ulid']}",
                why_it_matters=(
                    "Classification is unknown or low-confidence "
                    f"(kind={entry['effective_kind']}, "
                    f"confidence={entry['classification_confidence']}); "
                    "it stays review-required until a reviewer corrects it."
                ),
                blocking_workstreams=[WorkstreamId.DATA_ROOM],
                status=OpenItemStatus.OPEN,
            )
        )

    for doc in documents:
        if doc.superseded_by_ulid is not None:
            continue
        if doc.lifecycle_status == "failed":
            add(
                OpenItem(
                    id=deterministic_id(scope, "open", "extraction_failed", doc.ulid),
                    title=f"Extraction failed for document {doc.ulid}",
                    why_it_matters="The document could not be extracted and needs a retry or replacement.",
                    blocking_workstreams=[WorkstreamId.DATA_ROOM],
                    status=OpenItemStatus.OPEN,
                )
            )
        elif doc.lifecycle_status == "review_required" and doc.ulid not in unknown_ulids:
            add(
                OpenItem(
                    id=deterministic_id(scope, "open", "review_required", doc.ulid),
                    title=f"Review document {doc.ulid}",
                    why_it_matters="The document is marked review-required and has not been reconciled.",
                    blocking_workstreams=[WorkstreamId.DATA_ROOM],
                    status=OpenItemStatus.OPEN,
                )
            )

    # Declared checklist expectations outside the template (e.g. "news").
    template_kinds = {kind for spec in _template(template) for kind in spec.kinds}
    live_kinds = {d.effective_kind for d in documents if d.superseded_by_ulid is None}
    for row in checklist:
        if row.kind in template_kinds or row.status not in ("missing", "requested"):
            continue
        if row.kind in live_kinds:
            continue
        add(
            OpenItem(
                id=deterministic_id(scope, "open", "missing_document", row.kind),
                title=f"Missing {row.kind} document",
                why_it_matters=f"The checklist expects a {row.kind} document that has not arrived.",
                blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
                status=(
                    OpenItemStatus.REQUESTED if row.status == "requested" else OpenItemStatus.OPEN
                ),
            )
        )

    return [item.model_dump(mode="json") for item in items.values()]


def assess(
    documents: Sequence[Document],
    checklist: Sequence[DocumentChecklist],
    *,
    template: str = DEFAULT_TEMPLATE,
    periods: Sequence[str] = (),
    deal_id: str | None = None,
) -> dict[str, Any]:
    """Readiness report for one deal's inventory (see module docstring)."""
    result = _analyse(documents, checklist, template=template, periods=periods)
    open_items = build_open_items(
        documents, checklist, template=template, periods=periods, deal_id=deal_id
    )
    result["deal_id"] = deal_id
    result["open_items"] = open_items
    result["counts"]["open_items"] = len(open_items)
    return result


def parse_periods(raw: str | Iterable[str] | None) -> list[str]:
    """Normalise a ``FY2023,FY2024`` query value (or iterable) to a list."""
    if raw is None:
        return []
    parts = raw.split(",") if isinstance(raw, str) else list(raw)
    return list(dict.fromkeys(p.strip() for p in parts if p and p.strip()))


__all__ = [
    "DEFAULT_TEMPLATE",
    "READINESS_TEMPLATES",
    "GroupSpec",
    "assess",
    "build_open_items",
    "parse_periods",
]
