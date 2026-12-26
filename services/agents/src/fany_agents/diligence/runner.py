"""Diligence workstream execution (DD Milestone 3).

Runs after graph/rule inputs and the specialist router resolve, before the
final response. Deterministic orchestration only: stage lifecycle, data-room
readiness counts, explicit skipped/blocked states. Findings are adapted in
Milestone 4 (``financial_dd.py``). A diligence failure yields a partial/failed
diligence result; it never changes legacy agent-run status semantics.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from fany_config.diligence import (
    ConclusionStatus,
    DiligenceRequest,
    DiligenceResult,
    DiligenceStage,
    OpenItem,
    StageStatus,
    WorkstreamId,
    WorkstreamResult,
)

from fany_agents.diligence.catalog import validate_catalog
from fany_agents.diligence.planner import PlannedWorkstream, plan_workstreams

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def deterministic_id(*parts: str) -> str:
    """Stable 26-char ULID-shaped ID from a documented deterministic key.

    Retry/resume of the same run inputs yields the same stage/open-item/
    finding IDs, so replays never duplicate register records (plan M4.6).
    """
    digest = hashlib.sha256("\x1f".join(parts).encode()).digest()
    value = int.from_bytes(digest[:17], "big") >> 6  # 130 bits
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def _now() -> datetime:
    return datetime.now(UTC)


def _stage(planned: PlannedWorkstream, status: StageStatus, **kw: Any) -> DiligenceStage:
    return DiligenceStage(
        stage_id=f"diligence:{planned.workstream.value}",
        workstream=planned.workstream,
        status=status,
        skill_id=planned.spec.skill_id,
        skill_version=planned.spec.skill_version,
        **kw,
    )


def _emit(progress_sink: Any | None, run_id: str, stage: DiligenceStage) -> None:
    if progress_sink is not None:
        progress_sink(
            run_id,
            stage.stage_id,
            status=stage.status.value,
            workstream=stage.workstream.value,
        )


def _data_room_assessment(graph_slice: dict[str, Any]) -> dict[str, Any]:
    nodes = [n for n in graph_slice.get("nodes", []) if isinstance(n, dict)]
    documents = [n for n in nodes if n.get("label") == "SourceDocument"]
    line_items = [n for n in nodes if n.get("label") == "LineItem"]
    with_provenance = [
        n for n in line_items if n.get("source_document_ulid") and n.get("page") is not None
    ]
    return {
        "document_count": len(documents),
        "line_item_count": len(line_items),
        "line_items_with_page_provenance": len(with_provenance),
        "readiness": (
            "ready"
            if documents and line_items
            else "partial"
            if documents or line_items
            else "blocked"
        ),
    }


def execute_diligence(
    *,
    request_snapshot: dict[str, Any],
    deal_id: str,
    run_id: str,
    adjusted_financials: dict[str, Any] | None,
    graph_slice: dict[str, Any],
    progress_sink: Any | None = None,
) -> DiligenceResult:
    validate_catalog()
    request = DiligenceRequest.model_validate(request_snapshot)
    planned = plan_workstreams(request)
    stages: list[DiligenceStage] = []
    open_items: list[OpenItem] = []
    findings: list[Any] = []
    conclusion = ConclusionStatus.NOT_ASSESSED
    workstream_results: list[WorkstreamResult] = []
    assessment = _data_room_assessment(graph_slice or {})

    for item in planned:
        ws = item.workstream
        started = _now()
        if not item.spec.enabled:
            stage = _stage(
                item,
                StageStatus.SKIPPED,
                started_at=started,
                finished_at=_now(),
                reason="not_enabled_in_phase",
            )
        elif ws is WorkstreamId.DATA_ROOM:
            if assessment["readiness"] == "blocked":
                stage = _stage(
                    item,
                    StageStatus.BLOCKED,
                    started_at=started,
                    finished_at=_now(),
                    reason="no extracted documents or line items available",
                )
                open_items.append(
                    OpenItem(
                        id=deterministic_id(run_id, "open", "data_room", "no_documents"),
                        title="Upload and extract data-room financial statements",
                        why_it_matters="FDD cannot assess figures without extracted statements",
                        blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
                    )
                )
            elif assessment["readiness"] == "partial":
                stage = _stage(
                    item,
                    StageStatus.PARTIAL,
                    started_at=started,
                    finished_at=_now(),
                    reason="documents or line items missing; readiness is partial",
                    evidence_count=int(assessment["line_item_count"]),
                    result_count=int(assessment["document_count"]),
                )
            else:
                stage = _stage(
                    item,
                    StageStatus.COMPLETE,
                    started_at=started,
                    finished_at=_now(),
                    evidence_count=int(assessment["line_items_with_page_provenance"]),
                    result_count=int(assessment["document_count"]),
                )
        elif ws is WorkstreamId.FINANCIAL_DD:
            if not adjusted_financials:
                stage = _stage(
                    item,
                    StageStatus.BLOCKED,
                    started_at=started,
                    finished_at=_now(),
                    reason="adjusted financials unavailable",
                )
                open_items.append(
                    OpenItem(
                        id=deterministic_id(run_id, "open", "financial_dd", "no_adjusted"),
                        title="Produce adjusted financials before FDD synthesis",
                        why_it_matters="Finding register derives from adjustments and flags",
                        blocking_workstreams=[WorkstreamId.FINANCIAL_DD],
                    )
                )
            else:
                from fany_config.adjusted_financials import AdjustedFinancials

                from fany_agents.diligence.financial_dd import build_finding_register

                findings, finding_open, conclusion = build_finding_register(
                    adjusted=AdjustedFinancials.model_validate(adjusted_financials),
                    context=request.context,
                    run_id=run_id,
                    graph_slice=graph_slice,
                )
                open_items.extend(finding_open)
                stage = _stage(
                    item,
                    StageStatus.COMPLETE,
                    started_at=started,
                    finished_at=_now(),
                    evidence_count=sum(len(f.source_refs) for f in findings),
                    result_count=len(findings),
                )
        else:  # pragma: no cover - catalog covers all IDs
            stage = _stage(item, StageStatus.SKIPPED, reason="not_enabled_in_phase")
        stages.append(stage)
        _emit(progress_sink, run_id, stage)
        workstream_results.append(
            WorkstreamResult(
                workstream=ws,
                skill_id=item.spec.skill_id,
                skill_version=item.spec.skill_version,
                status=stage.status,
                prerequisites=list(item.spec.prerequisites),
                outputs={"stage_id": stage.stage_id},
            )
        )

    return DiligenceResult(
        workflow=request.workflow,
        selected_workstreams=[p.workstream for p in planned],
        context_snapshot=request.context,
        stages=stages,
        findings=findings,
        open_items=open_items,
        workstream_results=workstream_results,
        conclusion_status=conclusion,
        ingestion_assessment=assessment,
    )


__all__ = ["deterministic_id", "execute_diligence"]
