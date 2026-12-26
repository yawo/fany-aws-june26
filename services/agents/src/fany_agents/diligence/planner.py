"""Workstream planner (DD Milestone 3).

Rules (plan M3.3): no diligence request = no work; ``financial_dd`` selects
data room + FDD; ``full_dd`` adds requested optional streams. Optional
streams that are not enabled in this phase are planned explicitly so the
runner can report them ``skipped`` — never silently omitted.
"""

from __future__ import annotations

from dataclasses import dataclass

from fany_config.diligence import DiligenceRequest, DiligenceWorkflow, WorkstreamId

from fany_agents.diligence.catalog import CATALOG, WorkstreamSpec

_BASE = (WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD)
_ORDER = (
    WorkstreamId.DATA_ROOM,
    WorkstreamId.FINANCIAL_DD,
    WorkstreamId.COMMERCIAL_DD,
    WorkstreamId.LBO_REVIEW,
    WorkstreamId.SPA_REVIEW,
)


@dataclass(frozen=True)
class PlannedWorkstream:
    spec: WorkstreamSpec
    requested: bool

    @property
    def workstream(self) -> WorkstreamId:
        return self.spec.workstream


def plan_workstreams(request: DiligenceRequest | None) -> list[PlannedWorkstream]:
    if request is None:
        return []
    selected: set[WorkstreamId] = set(_BASE)
    if request.workflow is DiligenceWorkflow.FULL_DD:
        selected.update(request.workstreams)
    else:
        # financial_dd: base streams execute; explicitly requested optional
        # streams are still planned so they report skipped, not omitted.
        selected.update(request.workstreams)
    return [
        PlannedWorkstream(spec=CATALOG[ws], requested=ws in request.workstreams)
        for ws in _ORDER
        if ws in selected
    ]


__all__ = ["PlannedWorkstream", "plan_workstreams"]
