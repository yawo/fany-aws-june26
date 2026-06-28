"""FastAPI application for the rules engine service (AGENTS_04).

Exposes:
    GET  /healthz /readyz        Liveness + readiness (via fany_obs).
    GET  /rules/releases/current Active release (version + rules[]).
    POST /rules/releases         Create a versioned release.
    POST /rules/releases/{v}/activate  Activate a release (rollback = re-activate old).
    GET  /rules                  List rules (optionally filtered by status).
    POST /rules/run?deal_id=...  Evaluate active release against a graph slice.
    POST /rules/feedback         Practitioner feedback (AGENTS_08 -> AGENTS_04).
    POST /rules/export-training?deal_id=...  Future SFT export (gated).
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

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


def create_app(runner: RulesRunner | None = None) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("rules", ready_fn=lambda: True)
    app = base
    app.state.runner = runner
    app.state.seeded = False

    def _runner() -> RulesRunner:
        if app.state.runner is not None:
            return app.state.runner  # type: ignore[no-any-return]
        store = _build_store()
        r = RulesRunner(store=store)
        app.state.runner = r
        return r

    def _ensure_seeded() -> None:
        if getattr(app.state, "seeded", False):
            return
        runner = _runner()
        _seed_default_pack(runner.store, runner)
        app.state.seeded = True

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "rules"}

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
