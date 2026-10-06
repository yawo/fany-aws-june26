"""FastAPI application for the rules engine service (AGENTS_04).

Exposes:
    GET  /healthz /readyz        Liveness + readiness (via fany_obs).
    GET  /rules/releases/current Active release (version + rules[]).
    POST /rules/releases         Create a versioned release.
    POST /rules/releases/{v}/activate  Activate a release (rollback = re-activate old).
    GET  /rules                  List rules (optionally filtered by status).
    POST /rules/run?deal_id=...  Evaluate active release against a graph slice.
    POST /rules/feedback         Practitioner feedback (AGENTS_08 -> AGENTS_04).
    POST /rules/feedback/poll   Drain the feedback stream (operability).
    POST /rules/export-training?deal_id=...  Future SFT export (gated).
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fany_config import (
    BenchmarkDistribution,
    BenchmarkKey,
    BenchmarkSource,
    benchmark_observations,
)
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from fany_rules.benchmarks import BenchmarkStore, get_benchmark_store
from fany_rules.pack import default_data_root, load_pack
from fany_rules.rule import (
    FeedbackRecord,
    FeedbackRequest,
    Release,
    RuleStatus,
)
from fany_rules.runner import RulesRunner
from fany_rules.store import RuleStore, build_store

# --------------------------------------------------------------------------- models


class CreateReleaseRequest(BaseModel):
    version: str = Field(..., description="Release semver label, e.g. '1.4.0'.")
    rule_keys: list[tuple[str, str]] = Field(
        default_factory=list,
        description="List of (rule_id, rule_version) pairs to include.",
    )
    notes: str | None = None
    activate: bool = Field(default=True, description="Activate the release on creation.")


class ReleaseResponse(BaseModel):
    version: str
    active: bool
    created_ts: str
    notes: str | None
    rules: list[dict[str, Any]]


class RunRequest(BaseModel):
    graph_slice: dict[str, Any] = Field(
        ..., description="Deal graph slice as returned by AGENTS_02 GET /graph/query."
    )


class BenchmarkRecordRequest(BaseModel):
    """Body for ``POST /benchmarks/record`` — bucketing dims only, no names."""

    adjustment_type: str
    sector: str
    size_band: str
    value: float = Field(..., description="Adjustment intensity, e.g. % of EBITDA.")
    source: str = Field(default="engagement", description="'public' | 'engagement'.")


class BenchmarkAnalysisRequest(BaseModel):
    """Body for ``POST /benchmarks/record-analysis`` — the write-on-completion hook.

    Carries the completed run's adjustments + reported EBITDA + the deal's
    anonymised dimensions (sector/size_band) — never a company name.
    """

    adjustments: list[dict[str, Any]]
    reported_ebitda: float | None
    sector: str
    size_band: str
    source: str = Field(default="engagement", description="'public' | 'engagement'.")


class TrainingExportResponse(BaseModel):
    deal_id: str
    enabled: bool
    records: list[dict[str, Any]]


# --------------------------------------------------------------------------- helpers


def _build_store() -> RuleStore:
    from fany_config import get_settings

    settings = get_settings()
    # The rules service uses postgres in production; in-memory when not
    # configured (dev + hermetic tests).
    return build_store(dsn=settings.postgres_dsn)


def _seed_default_pack(store: RuleStore, runner: RulesRunner) -> int:
    """Load the CFI base pack into the store if it is empty.

    Returns the number of rules loaded. Called on first request so the
    service is usable immediately after boot without a separate seed step.
    Also cuts + activates a default ``1.0.0`` release from the seeded rules
    so ``GET /rules/releases/current`` returns a non-empty, versioned ruleset
    out of the box (PRD expects a default active release like "rules engine v1.4").
    """
    if store.list_rules():
        return 0
    pack_dir = default_data_root() / "cfi"
    rules = load_pack(pack_dir)
    for rule in rules:
        store.upsert_rule(rule)
    if store.current_release() is None and rules:
        store.create_release("1.0.0", [r.key for r in rules], notes="CFI base release")
        store.activate_release("1.0.0")
    return len(rules)


def _release_to_response(store: RuleStore, release: Release) -> ReleaseResponse:
    rules: list[dict[str, Any]] = []
    for rule_id, version in release.rule_keys:
        rule = store.get_rule(rule_id, version)
        if rule is not None:
            rules.append(rule.model_dump(mode="json"))
    return ReleaseResponse(
        version=release.version,
        active=release.active,
        created_ts=release.created_ts,
        notes=release.notes,
        rules=rules,
    )


def create_app(
    runner: RulesRunner | None = None,
    *,
    feedback_consumer: Any | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("rules", ready_fn=lambda: True)
    app = base
    app.state.runner = runner
    app.state.seeded = False
    app.state.feedback_consumer = None

    def _runner() -> RulesRunner:
        if app.state.runner is not None:
            return app.state.runner  # type: ignore[no-any-return]
        store = _build_store()
        r = RulesRunner(store=store)
        app.state.runner = r
        return r

    # FULL_REVIEW_1 E3: drain the ``fany:feedback`` Redis stream for the
    # lifetime of the app so AGENTS_08's feedback.received events stage pending
    # rule versions without a direct HTTP call (docs/history/EXEC.md Wave 4). The consumer
    # is a no-op when Redis is not configured (hermetic tests / dev); the
    # lifespan loop still runs but each poll returns 0 immediately.
    def _build_feedback_consumer() -> Any:
        from fany_config import get_settings

        from fany_rules.consumer import build_feedback_consumer

        settings = get_settings()
        return build_feedback_consumer(_runner(), redis_url=settings.redis_url)

    if feedback_consumer is not None:
        consumer: Any = feedback_consumer
    elif runner is not None:
        # Tests inject a runner (in-memory store) -> no-op consumer so the
        # lifespan loop never touches Redis.
        from fany_rules.consumer import NullFeedbackConsumer

        consumer = NullFeedbackConsumer()
    else:
        # Production: build the real consumer lazily on first poll (deferred so
        # a missing Redis at boot does not crash the service).
        _deferred: dict[str, Any] = {}

        class _DeferredConsumer:
            def poll_once(self) -> int:
                if "consumer" not in _deferred:
                    _deferred["consumer"] = _build_feedback_consumer()
                return int(_deferred["consumer"].poll_once())

        consumer = _DeferredConsumer()
    app.state.feedback_consumer = consumer

    from fany_rules.loop import build_lifespan

    lifespan = build_lifespan(feedback_consumer=consumer)
    # Rebuild the base app with the lifespan attached (FastAPI lifespan must
    # be set at construction; the no-op ready_fn is preserved).
    base = build_health_app("rules", ready_fn=lambda: True, lifespan=lifespan)
    app = base
    app.state.runner = runner
    app.state.seeded = False
    app.state.feedback_consumer = consumer
    # Persist the benchmark corpus to postgres when RULES_DATABASE_URL is set
    # (Fable review P0 #1: the moat must accumulate across restarts + replicas);
    # in-memory otherwise. Dedicated env var keeps hermetic tests in-memory.
    app.state.benchmarks = get_benchmark_store(os.environ.get("RULES_DATABASE_URL"))

    def _benchmarks() -> BenchmarkStore:
        return app.state.benchmarks  # type: ignore[no-any-return]

    def _ensure_seeded() -> None:
        if getattr(app.state, "seeded", False):
            return
        runner = _runner()
        _seed_default_pack(runner.store, runner)
        app.state.seeded = True

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "rules"}

    # ------------------------------------------------------- benchmarks (AGENTS_25)

    @app.post("/benchmarks/record", status_code=201)
    async def record_benchmark(body: BenchmarkRecordRequest) -> dict[str, str]:
        """Record one adjustment-intensity observation.

        Called on every completed analysis version. The body carries only
        bucketing dimensions (sector/size_band) — never a company name — so
        anonymisation is structural.
        """
        _benchmarks().record(
            BenchmarkKey(
                adjustment_type=body.adjustment_type,
                sector=body.sector,
                size_band=body.size_band,
            ),
            body.value,
            BenchmarkSource(body.source),
        )
        return {"status": "recorded"}

    @app.post("/benchmarks/record-analysis", status_code=201)
    async def record_analysis(body: BenchmarkAnalysisRequest) -> dict[str, Any]:
        """Write-on-completion hook (AGENTS_25): record every adjustment's
        intensity from a completed analysis version, anonymously."""
        obs = benchmark_observations(
            body.adjustments,
            reported_ebitda=body.reported_ebitda,
            sector=body.sector,
            size_band=body.size_band,
        )
        source = BenchmarkSource(body.source)
        for key, value in obs:
            _benchmarks().record(key, value, source)
        return {"status": "recorded", "count": len(obs)}

    @app.get("/benchmarks/adjustment/{adjustment_type}", response_model=BenchmarkDistribution)
    async def benchmark_distribution(
        adjustment_type: str,
        sector: Annotated[str, "Sector bucket"],
        size_band: Annotated[str, "Size band bucket"],
    ) -> BenchmarkDistribution:
        """Distribution for a bucket; ``insufficient=True`` when n < MIN_CORPUS."""
        return _benchmarks().get(
            BenchmarkKey(adjustment_type=adjustment_type, sector=sector, size_band=size_band)
        )

    @app.get("/benchmarks/adjustment/{adjustment_type}/position")
    async def benchmark_position(
        adjustment_type: str,
        sector: Annotated[str, "Sector bucket"],
        size_band: Annotated[str, "Size band bucket"],
        value: Annotated[float, "This deal's adjustment intensity"],
    ) -> dict[str, Any]:
        """Where this deal sits vs the corpus — the "this target: p78 (n=23)" chip.

        Returns ``insufficient=True`` (no percentile) when n < MIN_CORPUS, so we
        never fake statistical confidence to a numerate buyer.
        """
        from fany_config import percentile_rank

        key = BenchmarkKey(adjustment_type=adjustment_type, sector=sector, size_band=size_band)
        dist = _benchmarks().get(key)
        values = _benchmarks().values(key)
        return {
            "adjustment_type": adjustment_type,
            "value": value,
            "n": dist.n,
            "insufficient": dist.insufficient,
            "percentile": None if dist.insufficient else percentile_rank(values, value),
            "p25": dist.p25,
            "p50": dist.p50,
            "p75": dist.p75,
            "source_mix": dist.source_mix,
        }

    @app.get("/benchmarks/corpus")
    async def benchmark_corpus() -> dict[str, Any]:
        """AGENTS_25 moat metric: total observations + bucket count + source mix
        (public seed vs live engagements) — the founder/investor corpus-growth stat."""
        summary: dict[str, Any] = _benchmarks().corpus_summary()
        return summary

    @app.get("/rules")
    async def list_rules(
        status: Annotated[str | None, "Filter by status (draft|active|superseded)"] = None,
    ) -> dict[str, Any]:
        _ensure_seeded()
        runner = _runner()
        rule_status: RuleStatus | None = None
        if status is not None:
            try:
                rule_status = RuleStatus(status)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        rules = runner.store.list_rules(status=rule_status)
        return {"rules": [r.model_dump(mode="json") for r in rules], "count": len(rules)}

    @app.get("/rules/releases/current", response_model=ReleaseResponse)
    async def current_release() -> ReleaseResponse:
        _ensure_seeded()
        runner = _runner()
        release = runner.store.current_release()
        if release is None:
            raise HTTPException(404, "no active release")
        return _release_to_response(runner.store, release)

    @app.get("/rules/releases", response_model=list[ReleaseResponse])
    async def list_releases() -> list[ReleaseResponse]:
        runner = _runner()
        releases = runner.store.list_releases()
        return [_release_to_response(runner.store, r) for r in releases]

    @app.post("/rules/releases", response_model=ReleaseResponse, status_code=201)
    async def create_release(body: CreateReleaseRequest, response: Response) -> ReleaseResponse:
        runner = _runner()
        try:
            release = runner.store.create_release(body.version, body.rule_keys, notes=body.notes)
            if body.activate:
                release = runner.store.activate_release(body.version)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        response.status_code = 201
        return _release_to_response(runner.store, release)

    @app.post("/rules/releases/{version}/activate", response_model=ReleaseResponse)
    async def activate_release(version: str) -> ReleaseResponse:
        runner = _runner()
        try:
            release = runner.store.activate_release(version)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return _release_to_response(runner.store, release)

    @app.post("/rules/run")
    async def run_rules(
        body: RunRequest,
        deal_id: Annotated[str, "Deal ULID to evaluate the active release against"],
    ) -> dict[str, Any]:
        _ensure_seeded()
        runner = _runner()
        result = runner.run(deal_id, body.graph_slice)
        return result.to_dict()

    @app.post("/rules/feedback", response_model=FeedbackRecord, status_code=201)
    async def post_feedback(body: FeedbackRequest, response: Response) -> FeedbackRecord:
        runner = _runner()
        try:
            record = runner.record_feedback(body)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        response.status_code = 201 if record.new_rule_version else 200
        return record

    @app.get("/rules/feedback", response_model=list[FeedbackRecord])
    async def list_feedback(rule_id: str | None = None) -> list[FeedbackRecord]:
        runner = _runner()
        return runner.store.list_feedback(rule_id=rule_id)

    @app.get("/rules/changelog")
    async def rules_changelog(deal_ids: str | None = None) -> dict[str, Any]:
        """Client-facing changelog (AGENTS_29): validations behind the engine.

        ``deal_ids`` (comma-joined, set by the BFF from the org's own deals)
        attributes "your fund"'s contribution; omit for the anonymous total.
        """
        from fany_rules.changelog import rule_changelog

        runner = _runner()
        release = runner.store.current_release()
        own = {d.strip() for d in (deal_ids or "").split(",") if d.strip()}
        return rule_changelog(
            runner.store.list_feedback(),
            release_version=release.version if release else None,
            own_deal_ids=own,
        )

    @app.post("/rules/feedback/poll")
    async def poll_feedback() -> dict[str, Any]:
        """Drain one batch from the ``fany:feedback`` Redis stream into the store.

        Returns the number of feedback rows staged (rejected/modified decisions
        that produced a new pending rule version). No-op when Redis is not
        configured (hermetic). Mirrors ``POST /audit/bus/poll`` for
        operability: an operator can force a drain without waiting for the
        lifespan background loop.
        """
        consumer = app.state.feedback_consumer
        if consumer is None:
            return {"staged": 0}
        staged = consumer.poll_once()
        return {"staged": staged}

    @app.post("/rules/sec/ingest")
    async def ingest_sec_corpus_endpoint() -> dict[str, Any]:
        """Ingest the on-disk SEC comment-letter corpus as draft rule candidates (E2).

        Mirrors the arq ``ingest_sec_batch`` task so an operator can force an
        ingestion run without waiting for the daily cron. Idempotent (re-running
        upserts the same drafts). Returns a summary ``{letters, candidates,
        stored, errors}``.
        """
        from fany_rules.sec_ingest import ingest_sec_corpus

        _ensure_seeded()
        runner = _runner()
        # Ingest into the app's rule store (the same store the release +
        # feedback endpoints use) so the staged drafts are queryable via
        # GET /rules?status=draft immediately, not a separate process-local store.
        return ingest_sec_corpus(store=runner.store)

    @app.post("/rules/export-training")
    async def export_training(
        body: RunRequest,
        deal_id: Annotated[str, "Deal ULID to export firings for"],
    ) -> dict[str, Any]:
        from fany_rules.training import build_training_records, export_enabled

        if not export_enabled():
            raise HTTPException(
                status_code=503,
                detail=(
                    "Training export is gated by TRAINING_EXPORT_ENABLED=false until month 18. "
                    "See docs/training_data_export.md."
                ),
            )
        runner = _runner()
        result = runner.run(deal_id, body.graph_slice)
        rules_by_key = {(r.id, r.version): r for r in runner.store.list_rules()}
        feedback_map = {
            (f.rule_id, f.rule_version): f.model_dump(mode="json")
            for f in runner.store.list_feedback()
        }
        records = build_training_records(
            rules_by_key=rules_by_key,
            graph_slice=body.graph_slice,
            adjustments=result.adjustments,
            flags=result.flags,
            feedback=feedback_map,
            deal_id=deal_id,
        )
        return {"deal_id": deal_id, "enabled": True, "records": records}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("RULES_PORT", "8084")))
