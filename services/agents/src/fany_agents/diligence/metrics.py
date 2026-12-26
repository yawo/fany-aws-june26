"""Operational diligence metrics (DD Milestone 12).

Pure aggregation over persisted ``DiligenceResult`` objects: stage
duration, blocked/partial rates, evidence coverage and review overrides.
No source excerpts, titles, or amounts are ever emitted — counts and
rates only, safe for logs/dashboards.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from fany_config.diligence import DiligenceResult, FindingStatus, StageStatus


def summarize_diligence_metrics(results: list[DiligenceResult]) -> dict[str, Any]:
    stages = [s for r in results for s in r.stages]
    findings = [f for r in results for f in r.findings]
    durations: dict[str, list[float]] = {}
    for stage in stages:
        if stage.started_at and stage.finished_at:
            seconds = (stage.finished_at - stage.started_at).total_seconds()
            durations.setdefault(stage.workstream.value, []).append(max(0.0, seconds))
    status_counts = Counter(s.status.value for s in stages)
    total_stages = len(stages) or 1
    with_refs = sum(1 for f in findings if f.source_refs)
    return {
        "runs": len(results),
        "stages": len(stages),
        "stage_status_counts": dict(status_counts),
        "blocked_rate": status_counts.get(StageStatus.BLOCKED.value, 0) / total_stages,
        "partial_rate": status_counts.get(StageStatus.PARTIAL.value, 0) / total_stages,
        "skipped_rate": status_counts.get(StageStatus.SKIPPED.value, 0) / total_stages,
        "stage_duration_seconds_avg": {
            ws: sum(values) / len(values) for ws, values in sorted(durations.items())
        },
        "findings": len(findings),
        "evidence_coverage": (with_refs / len(findings)) if findings else None,
        "review_overrides": sum(
            1
            for f in findings
            if f.reviewer and f.status in (FindingStatus.ACCEPTED, FindingStatus.REJECTED)
        ),
        "open_items": sum(len(r.open_items) for r in results),
        "conclusion_counts": dict(Counter(r.conclusion_status.value for r in results)),
        "workflow_versions": sorted({r.workflow_version for r in results}),
        "skill_versions": sorted(
            {wr.skill_version for r in results for wr in r.workstream_results}
        ),
        "prompt_template_versions": sorted(
            {
                wr.prompt_template_version
                for r in results
                for wr in r.workstream_results
                if wr.prompt_template_version
            }
        ),
    }


__all__ = ["summarize_diligence_metrics"]
