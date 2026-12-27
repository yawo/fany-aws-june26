"""DD Milestone 12: rollout flags, versioning, metrics, billing separation."""

from __future__ import annotations

from fany_agents.diligence import execute_diligence
from fany_agents.diligence.metrics import summarize_diligence_metrics
from fany_config.diligence import StageStatus, WorkstreamId
from fany_config.settings import Settings

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
ADJUSTED = {
    "deal_id": DEAL,
    "run_id": RUN,
    "reported": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "adjustments": [],
    "adjusted": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "flags": [],
    "confidence": 0.9,
}
REQ = {
    "workflow": "full_dd",
    "workstreams": ["commercial_dd", "lbo_review", "spa_review"],
}


def _settings(**kw: object) -> Settings:
    base = {
        "llm_fast_extract_openai_base_url": "http://x",
        "llm_fast_extract_openai_model": "m",
        "llm_fast_extract_openai_api_key": "k",
        "llm_judgment_openai_base_url": "http://x",
        "llm_judgment_openai_model": "m",
        "llm_judgment_openai_api_key": "k",
        "llm_critical_flag_openai_base_url": "http://x",
        "llm_critical_flag_openai_model": "m",
        "llm_critical_flag_openai_api_key": "k",
        "postgres_dsn": "postgresql://x",
        "falkordb_url": "redis://x",
        "minio_endpoint": "x",
        "minio_root_user": "x",
        "minio_root_password": "x",
        "redis_url": "redis://x",
        "document_encryption_key": "x",
    }
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def test_safe_default_flags_and_fail_closed_parsing() -> None:
    assert _settings().diligence_enabled_workstreams() == frozenset({"data_room", "financial_dd"})
    assert _settings(
        fany_diligence_enabled_workstreams="data_room,financial_dd,lbo_review,bogus"
    ).diligence_enabled_workstreams() == frozenset({"data_room", "financial_dd", "lbo_review"})
    assert _settings(
        fany_diligence_enabled_workstreams="bogus,,"
    ).diligence_enabled_workstreams() == frozenset({"data_room", "financial_dd"})
    assert _settings().fany_diligence_external_research_enabled is False


def test_disabled_workstreams_skip_with_flag_reason() -> None:
    result = execute_diligence(
        request_snapshot=REQ,
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=ADJUSTED,
        graph_slice={"nodes": [], "edges": []},
        enabled_workstreams=frozenset({"data_room", "financial_dd"}),
    )
    by_ws = {s.workstream: s for s in result.stages}
    for ws in (WorkstreamId.COMMERCIAL_DD, WorkstreamId.LBO_REVIEW, WorkstreamId.SPA_REVIEW):
        assert by_ws[ws].status is StageStatus.SKIPPED
        assert by_ws[ws].reason == "feature_flag_disabled"
    assert result.commercial_case is None and result.model_assessment is None
    # Versioning recorded in every workstream result (M12.2).
    assert all(
        wr.prompt_template_version == "none-deterministic-1.0" and wr.skill_version
        for wr in result.workstream_results
    )


def test_metrics_counts_only_no_excerpts() -> None:
    result = execute_diligence(
        request_snapshot=REQ,
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=ADJUSTED,
        graph_slice={"nodes": [], "edges": []},
    )
    metrics = summarize_diligence_metrics([result])
    assert metrics["runs"] == 1
    assert metrics["stages"] == len(result.stages)
    assert 0.0 <= metrics["blocked_rate"] <= 1.0
    assert metrics["prompt_template_versions"] == ["none-deterministic-1.0"]
    assert metrics["workflow_versions"] == [result.workflow_version]
    blob = str(metrics)
    assert "Finding" not in blob and "EUR" not in blob  # no excerpts/amounts


def test_diligence_selection_does_not_change_billing_mode() -> None:
    # Billing derives from screening/full mode; the diligence object is a
    # separate additive field and carries no price/mode of its own.
    from fany_config.diligence import DiligenceRequest

    req = DiligenceRequest.model_validate(REQ)
    assert not hasattr(req, "mode")
    assert "price" not in req.model_dump()
