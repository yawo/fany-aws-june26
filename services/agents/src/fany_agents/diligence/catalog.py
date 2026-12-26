"""Workstream catalog (DD Milestone 3).

Metadata only: stable IDs, skill source, prerequisites, output schema and
rollout status. No prompt assets and no runtime reading of skill markdown —
the catalog is deterministic orchestration data (plan §3 rule 2, M3.6).
"""

from __future__ import annotations

from dataclasses import dataclass

from fany_config.diligence import WorkstreamId

SKILL_VERSION = "0.1.0"

# M12: no prompt templates are packaged yet — every workstream is
# deterministic code. The version is still recorded in every result so a
# future prompt-packaged workstream is distinguishable in audit/replay.
PROMPT_TEMPLATE_VERSION = "none-deterministic-1.0"


@dataclass(frozen=True)
class WorkstreamSpec:
    workstream: WorkstreamId
    skill_id: str
    skill_version: str
    source_path: str
    scope: str
    prerequisites: tuple[str, ...]
    output_schema: str
    external_data_policy: str
    rollout_status: str  # enabled | not_enabled_in_phase

    @property
    def enabled(self) -> bool:
        return self.rollout_status == "enabled"


CATALOG: dict[WorkstreamId, WorkstreamSpec] = {
    WorkstreamId.DATA_ROOM: WorkstreamSpec(
        workstream=WorkstreamId.DATA_ROOM,
        skill_id="data-room-ingestion",
        skill_version=SKILL_VERSION,
        source_path="research/skills/data-room-ingestion/SKILL.md",
        scope="Data-room readiness assessment over extracted documents",
        prerequisites=("uploaded_documents",),
        output_schema="ingestion_assessment",
        external_data_policy="no_external_research",
        rollout_status="enabled",
    ),
    WorkstreamId.FINANCIAL_DD: WorkstreamSpec(
        workstream=WorkstreamId.FINANCIAL_DD,
        skill_id="financial-due-diligence",
        skill_version=SKILL_VERSION,
        source_path="research/skills/financial-due-diligence/SKILL.md",
        scope="FDD finding register from adjusted financials",
        prerequisites=("adjusted_financials",),
        output_schema="findings",
        external_data_policy="no_external_research",
        rollout_status="enabled",
    ),
    WorkstreamId.COMMERCIAL_DD: WorkstreamSpec(
        workstream=WorkstreamId.COMMERCIAL_DD,
        skill_id="commercial-due-diligence",
        skill_version=SKILL_VERSION,
        source_path="research/skills/commercial-due-diligence/SKILL.md",
        scope="Evidence-graded commercial case",
        prerequisites=("plan_drivers", "external_evidence"),
        output_schema="commercial_case",
        external_data_policy="code_name_only",
        rollout_status="enabled",
    ),
    WorkstreamId.LBO_REVIEW: WorkstreamSpec(
        workstream=WorkstreamId.LBO_REVIEW,
        skill_id="lbo-modeling",
        skill_version=SKILL_VERSION,
        source_path="research/skills/lbo-modeling/SKILL.md",
        scope="LBO input provenance and integrity review",
        prerequisites=("reviewed_adjusted_ebitda", "net_debt", "nwc"),
        output_schema="model_assessment",
        external_data_policy="no_external_research",
        rollout_status="enabled",
    ),
    WorkstreamId.SPA_REVIEW: WorkstreamSpec(
        workstream=WorkstreamId.SPA_REVIEW,
        skill_id="spa-financial-mechanics",
        skill_version=SKILL_VERSION,
        source_path="research/skills/spa-financial-mechanics/SKILL.md",
        scope="SPA financial-mechanics issue register for counsel",
        prerequisites=("accepted_findings", "spa_or_term_sheet"),
        output_schema="spa_issues",
        external_data_policy="no_external_research",
        rollout_status="enabled",
    ),
}


def get_spec(workstream: WorkstreamId) -> WorkstreamSpec:
    return CATALOG[workstream]


def validate_catalog() -> None:
    """Fail closed on duplicate skill names or missing canonical IDs."""
    skill_ids = [spec.skill_id for spec in CATALOG.values()]
    if len(skill_ids) != len(set(skill_ids)):
        raise ValueError(f"duplicate skill ids in catalog: {skill_ids}")
    if set(CATALOG) != set(WorkstreamId):
        raise ValueError("catalog must register exactly the five canonical workstreams")


__all__ = [
    "CATALOG",
    "PROMPT_TEMPLATE_VERSION",
    "SKILL_VERSION",
    "WorkstreamSpec",
    "get_spec",
    "validate_catalog",
]
