"""FastAPI application for the agent harness service (AGENTS_05).

Exposes:
    GET  /healthz /readyz        Liveness + readiness (via fany_obs).
    POST /agents/run?deal_id=... Start a pipeline run; returns the run envelope.
    GET  /agents/runs/{id}       Return run state (resumable).

The harness runs deer-flow in-process (no per-subagent docker) and dispatches
to specialist agents registered in the in-process registry. AGENTS_06 registers
AGENTS_06's default specialists are registered on boot via
`fany_agents.specialists.default_registry`; with no specialists registered
a valid (empty) AdjustedFinancials.
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from fany_agents.harness import AgentsRunner
from fany_agents.harness.audit import NullAuditBus
from fany_agents.harness.runner import AgentsRunner as _Runner  # noqa: F401  (re-export)
from fany_agents.signal import compute_signal
from fany_agents.specialists import default_registry

# --------------------------------------------------------------------------- models


class RunRequest(BaseModel):
    graph_slice: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional deal graph slice as returned by AGENTS_02 GET /graph/query. "
            "When omitted the harness fetches it from the graph service."
        ),
    )
    rule_adjustments: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional rule adjustments (AGENTS_04). Fetched from the rules service when omitted.",
    )
    rule_flags: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional rule flags (AGENTS_04). Fetched from the rules service when omitted.",
    )
    organization_id: str | None = Field(
        default=None,
        description="Organization ID for billing (forwarded by the portal BFF from the principal's client_id).",
    )


class RunResponse(BaseModel):
    run_id: str
    deal_id: str
    status: str
    confidence: float | None
    adjusted_financials: dict[str, Any] | None
    started_at: str
    finished_at: str | None


class RunDetailResponse(BaseModel):
    run_id: str
    deal_id: str
    status: str
    started_at: str
    finished_at: str | None
    dispatched: list[str]
    failed_agents: list[str]
    results_count: int
    adjusted_financials: dict[str, Any] | None
    confidence: float | None
    transitions: list[dict[str, Any]]


# --------------------------------------------------------------------------- app


def create_app(runner: AgentsRunner | None = None) -> FastAPI:
    from fany_obs import LLMCostTracker, build_health_app, mount_llm_metrics

    base = build_health_app("agents", ready_fn=lambda: True)
    app = base
    app.state.runner = runner
    # FULL_REVIEW_1 D3: mount /metrics/llm on every LLM-calling service so the
    # cost moat is observable per service. In-process tracker (no DB) so the
    # endpoint is available in dev; production wires a postgres-backed tracker
    # at startup via fany_llm.set_tracker.
    try:
        mount_llm_metrics(app, LLMCostTracker())
    except Exception:  # pragma: no cover - mount must never break boot
        pass

    def _runner() -> AgentsRunner:
        if app.state.runner is not None:
            return app.state.runner  # type: ignore[no-any-return]
        r = AgentsRunner(
            registry=default_registry(),
            audit_bus=NullAuditBus(),
        )
        app.state.runner = r
        return r

    def _run_store() -> Any:
        # FULL_REVIEW_1 G1: persist runs to postgres when AGENTS_DATABASE_URL (or
        # the shared POSTGRES_DSN) is set, so a restart does not lose the run
        # list + adjusted_financials. Falls back to the in-memory store (hermetic
        # tests / dev) when neither is configured.
        import os

        from fany_agents.harness import get_run_store

        # FULL_REVIEW_1 G1: only persist when AGENTS_DATABASE_URL is explicitly
        # set (production compose). Do not fall back to POSTGRES_DSN (hermetic
        # tests set it but have no agent_runs table).
        dsn = os.environ.get("AGENTS_DATABASE_URL")
        return get_run_store(dsn)

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "agents"}

    @app.post("/agents/run", response_model=RunResponse, status_code=201)
    async def start_run(
        body: RunRequest,
        deal_id: Annotated[str, "Deal ULID to run the pipeline for"],
    ) -> RunResponse:
        runner = _runner()
        state = runner.start_run(
            deal_id,
            graph_slice=body.graph_slice,
            rule_adjustments=body.rule_adjustments,
            rule_flags=body.rule_flags,
            organization_id=body.organization_id,
        )
        return RunResponse(
            run_id=state.run_id,
            deal_id=state.deal_id,
            status=state.status,
            confidence=state.confidence,
            adjusted_financials=state.adjusted_financials,
            started_at=state.started_at,
            finished_at=state.finished_at,
        )

    @app.get("/agents/runs/{run_id}", response_model=RunDetailResponse)
    async def get_run(run_id: str) -> RunDetailResponse:
        state = _runner().get_run(run_id)
        if state is None:
            raise HTTPException(404, f"run {run_id!r} not found")
        data = state.to_dict()
        return RunDetailResponse(**data)

    @app.get("/agents/runs")
    async def list_runs() -> dict[str, Any]:
        store = _run_store()
        return {"runs": [r.to_dict() for r in store.all_runs()], "count": len(store.all_runs())}

    @app.get("/agents/signal/{deal_id}")
    async def get_signal(deal_id: str) -> dict[str, Any]:
        """Investment signal for a deal — PROCEED / CAUTION / DO_NOT_PROCEED.

        Derives from the latest run's per-agent confidence scores and
        the red-flag count (flags with materiality='high').
        """
        # ponytail: reuse _runner() to find the latest run for the deal
        store = _run_store()
        runs = [r for r in store.all_runs() if r.deal_id == deal_id]
        if not runs:
            raise HTTPException(404, f"no runs found for deal {deal_id!r}")
        latest = max(runs, key=lambda r: r.started_at)
        # Extract confidence scores from component breakdown
        components = latest.to_dict().get("components", []) if hasattr(latest, "to_dict") else []
        af = latest.to_dict().get("adjusted_financials") if hasattr(latest, "to_dict") else None
        # Gather per-agent confidence values
        confidence_scores: list[float] = []
        for comp in components:
            if isinstance(comp, dict) and "value" in comp:
                confidence_scores.append(float(comp["value"]))
        # ponytail: fall back to overall confidence if no component breakdown
        if not confidence_scores and latest.confidence is not None:
            confidence_scores = [latest.confidence]
        # Count red flags (materiality=high flags from adjusted financials)
        red_flags = 0
        if isinstance(af, dict):
            for flag in af.get("flags", []):
                if isinstance(flag, dict) and flag.get("materiality") == "high":
                    red_flags += 1
        signal = compute_signal(confidence_scores, red_flags)
        avg = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.0
        return {
            "signal": signal.value,
            "confidence_avg": round(avg, 4),
            "red_flags": red_flags,
        }

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("AGENTS_PORT", "8085")))
