"""FastAPI application for the audit service (AGENTS_08).

Exposes the AGENTS_08 surface:
    GET  /healthz /readyz               Liveness + readiness (via fany_obs).
    GET  /audit/events                  Paginated audit events with filters.
    GET  /audit/trace/{entity_ulid}     Full provenance chain back to source.
    POST /audit/export                  Signed JSON audit trail download.
    POST /audit/events                  Direct ingest (HTTP producers).
    POST /anonymise                     Presidio anonymisation (mock or real).
    POST /feedback                      Practitioner feedback (auditable).
    GET  /feedback                      List feedback for a deal/rule.
    GET  /feedback/pending              Review queue (status=pending).

Hermetic by default: in-memory store + null feedback stream + mock anonymiser
when no live infra is configured (mirrors AGENTS_04/05).
"""

from __future__ import annotations

import os
from typing import Annotated, Any, cast

from fany_config import (
    AnonymiseRequest,
    AnonymiseResponse,
    AuditEvent,
    AuditEventType,
    Evidence,
    FeedbackDecision,
    FeedbackRecord,
    FeedbackRequest,
    FlagState,
    FlagStatus,
    FlagStatusUpdate,
    ProvenanceTrace,
)
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from fany_audit.anonymise import AnonymiseService, build_service
from fany_audit.bus import (
    AuditBusConsumer,
    build_feedback_stream,
)
from fany_audit.export import AuditExporter
from fany_audit.feedback import FeedbackPipeline
from fany_audit.flags import FlagLifecycleStore, get_flag_store
from fany_audit.store import AuditStore, DuplicateAuditEventError, build_store
from fany_audit.trace import (
    DocumentSource,
    InMemoryDocumentSource,
    NullGraphClient,
    ProvenanceWalker,
    get_page_cache,
    render_page_png,
    resolve_evidence,
)

# --------------------------------------------------------------------------- models


class IngestEventRequest(BaseModel):
    """Direct ingest body for ``POST /audit/events`` (HTTP producers)."""

    event: dict[str, Any] = Field(
        ..., description="A complete AuditEvent dict (validates against the schema)."
    )


class ExportResponse(BaseModel):
    deal_id: str
    schema_version: str
    exported_at: str
    count: int
    signature: str
    signed_by: str
    download_url: str


class EventsListResponse(BaseModel):
    deal_id: str | None
    count: int
    events: list[dict[str, Any]]


# --------------------------------------------------------------------------- helpers


def _build_store() -> Any:
    from fany_config import get_settings

    settings = get_settings()
    return build_store(dsn=settings.postgres_dsn)


def _build_anonymiser() -> AnonymiseService:
    from fany_config import get_settings

    settings = get_settings()
    return build_service(
        presidio_enabled=settings.presidio_enabled,
        presidio_endpoint=settings.presidio_endpoint,
    )


def _build_feedback_stream() -> Any:
    from fany_config import get_settings

    settings = get_settings()
    return build_feedback_stream(settings.redis_url)


def _build_export_signing_key() -> str:
    return os.environ.get("FANY_AUDIT_EXPORT_KEY", "fany-audit-export-dev-key")


# --------------------------------------------------------------------------- app


def create_app(
    *,
    store: Any | None = None,
    anonymiser: AnonymiseService | None = None,
    feedback_pipeline: FeedbackPipeline | None = None,
    walker: ProvenanceWalker | None = None,
    exporter: AuditExporter | None = None,
    bus_consumer: AuditBusConsumer | None = None,
    flags: FlagLifecycleStore | None = None,
    documents: DocumentSource | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    # FULL_REVIEW_1 E3: the audit-bus consumer must drain the ``fany:audit``
    # stream for the lifetime of the app, not just when an operator POSTs
    # ``/audit/bus/poll``. The lifespan loop runs ``poll_once`` on a short
    # interval; hermetic tests inject an in-memory store + null consumer so
    # the loop is a no-op (no live Redis).
    from fany_audit.loop import build_lifespan as build_audit_lifespan

    lifespan: Any = None
    # When the caller injected a store (hermetic tests), the lazily-built
    # consumer would target Redis; default to a no-op poller instead. In
    # production (no injected store) the consumer is built lazily on first
    # poll below, and the lifespan loop drains it.
    if store is not None and bus_consumer is None:
        from fany_audit.bus import NullAuditBusConsumer

        _hermetic_consumer = NullAuditBusConsumer()
        lifespan = build_audit_lifespan(feedback_consumer=_hermetic_consumer)
    elif bus_consumer is not None:
        lifespan = build_audit_lifespan(feedback_consumer=bus_consumer)
    else:
        # Production: build the real consumer lazily inside _bus(); the
        # lifespan loop needs a handle, so wrap a deferred resolver.
        _deferred: dict[str, Any] = {}

        class _DeferredConsumer:
            def poll_once(self) -> int:
                if "consumer" not in _deferred:
                    _deferred["consumer"] = _bus()
                return int(_deferred["consumer"].poll_once())

        lifespan = build_audit_lifespan(feedback_consumer=_DeferredConsumer())

    base = build_health_app("audit", ready_fn=lambda: True, lifespan=lifespan)
    app = base
    app.state.store = store
    app.state.anonymiser = anonymiser
    app.state.feedback_pipeline = feedback_pipeline
    app.state.walker = walker
    app.state.exporter = exporter
    app.state.bus_consumer = bus_consumer
    # Persist flag lifecycle to postgres when AUDIT_DATABASE_URL is set (Fable
    # review P0 #1: assignments + resolution notes must survive a restart);
    # in-memory otherwise. A dedicated env var (not POSTGRES_DSN) keeps hermetic
    # tests in-memory even though they set a dummy POSTGRES_DSN (mirrors the
    # agents run store's AGENTS_DATABASE_URL).
    app.state.flags = flags or get_flag_store(os.environ.get("AUDIT_DATABASE_URL"))
    app.state.documents = documents or InMemoryDocumentSource()
    # AGENTS_20 / P2 #14: rendered-page PNG cache behind the <1s warm-cache
    # gate. In-memory default; EVIDENCE_PAGE_CACHE=minio for prod replicas.
    app.state.page_cache = get_page_cache()
    # FULL_REVIEW_1 D3: mount /metrics/llm so the audit service's LLM-assisted
    # anonymisation + feedback path spend is observable.
    try:
        from fany_obs import LLMCostTracker, mount_llm_metrics

        mount_llm_metrics(app, LLMCostTracker())
    except Exception:  # pragma: no cover - mount must never break boot
        pass

    def _store() -> AuditStore:
        if app.state.store is not None:
            return cast(AuditStore, app.state.store)
        s = _build_store()
        app.state.store = s
        return cast(AuditStore, s)

    def _anonymiser() -> AnonymiseService:
        if app.state.anonymiser is not None:
            return cast(AnonymiseService, app.state.anonymiser)
        a = _build_anonymiser()
        app.state.anonymiser = a
        return a

    def _feedback() -> FeedbackPipeline:
        if app.state.feedback_pipeline is not None:
            return cast(FeedbackPipeline, app.state.feedback_pipeline)
        pipe = FeedbackPipeline(_store(), feedback_stream=_build_feedback_stream())
        app.state.feedback_pipeline = pipe
        return pipe

    def _walker() -> ProvenanceWalker:
        if app.state.walker is not None:
            return cast(ProvenanceWalker, app.state.walker)
        w = ProvenanceWalker(_store(), graph=NullGraphClient())
        app.state.walker = w
        return w

    def _exporter() -> AuditExporter:
        if app.state.exporter is not None:
            return cast(AuditExporter, app.state.exporter)
        ex = AuditExporter(_store(), signing_key=_build_export_signing_key())
        app.state.exporter = ex
        return ex

    def _bus() -> AuditBusConsumer:
        if app.state.bus_consumer is not None:
            return cast(AuditBusConsumer, app.state.bus_consumer)
        from fany_config import get_settings

        settings = get_settings()
        consumer = AuditBusConsumer(_store(), redis_url=settings.redis_url)
        app.state.bus_consumer = consumer
        return consumer

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "audit"}

    @app.get("/audit/events", response_model=EventsListResponse)
    async def list_events(
        deal_id: Annotated[str | None, Query(description="Filter by deal ULID.")] = None,
        since: Annotated[
            str | None, Query(description="ISO-8601 timestamp; events after this.")
        ] = None,
        event_type: Annotated[str | None, Query(description="Filter by event kind.")] = None,
        actor: Annotated[str | None, Query(description="Filter by producer.")] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> EventsListResponse:
        events = _store().list_events(
            deal_id=deal_id,
            since=since,
            event_type=event_type,
            actor=actor,
            limit=limit,
            offset=offset,
        )
        return EventsListResponse(
            deal_id=deal_id,
            count=len(events),
            events=[e.to_audit_row() for e in events],
        )

    @app.get("/audit/events/{ulid}")
    async def get_event(ulid: str) -> dict[str, Any]:
        event = _store().get(ulid)
        if event is None:
            raise HTTPException(404, f"audit event {ulid!r} not found")
        return dict(event.to_audit_row())

    @app.post("/audit/events", status_code=201)
    async def ingest_event(body: IngestEventRequest) -> dict[str, Any]:
        try:
            event = AuditEvent.model_validate(body.event)
        except Exception as exc:
            raise HTTPException(422, f"invalid AuditEvent: {exc}") from exc
        try:
            _store().append(event)
        except DuplicateAuditEventError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ulid": event.ulid, "status": "appended"}

    @app.post("/audit/bus/poll")
    async def poll_bus() -> dict[str, Any]:
        """Drain one batch from the Redis audit stream into the store.

        Returns the number of events appended. No-op when Redis is not
        configured (hermetic). Used by a background poller in production.
        """
        appended = _bus().poll_once()
        return {"appended": appended}

    @app.get("/audit/trace/{entity_ulid}", response_model=ProvenanceTrace)
    async def trace_entity(entity_ulid: str) -> ProvenanceTrace:
        return _walker().trace(entity_ulid)

    @app.get("/evidence/{adjustment_id}", response_model=Evidence)
    async def get_evidence(adjustment_id: str) -> Evidence:
        """AGENTS_20 drill-down: rule + version + confidence + source refs.

        The defensible view behind any number in the bridge / adjustment log /
        flags report. Returns an empty ``source_refs`` when the entity has no
        provenance (honest about what is defensible).
        """
        return resolve_evidence(_walker(), adjustment_id)

    @app.get("/evidence/document/{document_id}/page/{page}")
    async def render_evidence_page(
        document_id: str,
        page: int,
        adjustment_id: Annotated[
            str | None, Query(description="Auto-highlight this adjustment's cited region.")
        ] = None,
    ) -> Response:
        """AGENTS_20: the actual source page rendered as a PNG with the cited
        region highlighted. Highlights come from the adjustment's evidence
        (source_refs bbox on this page) when ``adjustment_id`` is supplied.
        """
        # M13 warm-cache gate: a repeat click serves the cached PNG without
        # touching the PDF (in-memory by default, MinIO across replicas when
        # EVIDENCE_PAGE_CACHE=minio). Keyed per adjustment because highlights
        # differ per adjustment.
        cache_key = f"{document_id}/{page}/{adjustment_id or ''}"
        cached = app.state.page_cache.get(cache_key)
        if cached is not None:
            return Response(content=cached, media_type="image/png")
        docs = cast(DocumentSource, app.state.documents)
        pdf = docs.get_pdf(document_id)
        if pdf is None:
            raise HTTPException(404, f"document {document_id!r} not available")
        highlights: list[tuple[float, float, float, float]] = []
        if adjustment_id is not None:
            ev = resolve_evidence(_walker(), adjustment_id)
            highlights = [
                ref.bbox
                for ref in ev.source_refs
                if ref.document_id == document_id and ref.page == page and ref.bbox is not None
            ]
        try:
            png = render_page_png(pdf, page, highlights=highlights)
        except IndexError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        app.state.page_cache.put(cache_key, png)
        return Response(content=png, media_type="image/png")

    # ----------------------------------------------------------- flag lifecycle

    def _flags() -> FlagLifecycleStore:
        return cast(FlagLifecycleStore, app.state.flags)

    _RESOLVED_TO_FEEDBACK = {
        FlagStatus.RESOLVED_REJECTED: FeedbackDecision.REJECTED,
        FlagStatus.RESOLVED_CONFIRMED: FeedbackDecision.CONFIRMED,
    }

    @app.put("/deals/{deal_id}/flags/{flag_id}/status", response_model=FlagState)
    async def set_flag_status(deal_id: str, flag_id: str, body: FlagStatusUpdate) -> FlagState:
        """AGENTS_22: move a flag through its lifecycle.

        Every change writes an audit envelope. A ``rejected`` or ``confirmed``
        resolution *is* rule feedback, so it also flows to the AGENTS_04 loop —
        one mechanism, two products.
        """
        from datetime import UTC, datetime

        state = _flags().set_status(
            deal_id,
            flag_id,
            status=body.status,
            assignee=body.assignee,
            resolution_note=body.resolution_note,
        )
        ts = datetime.now(UTC).isoformat()
        _store().append(
            AuditEvent(
                ts=ts,
                event=AuditEventType.FLAG_STATUS_CHANGED,
                actor=body.analyst_id,
                deal_id=deal_id,
                input_ref=flag_id,
                output_ref=flag_id,
                extra={
                    "status": body.status.value,
                    "assignee": state.assignee,
                    "resolution_note": state.resolution_note,
                },
            )
        )
        decision = _RESOLVED_TO_FEEDBACK.get(body.status)
        if decision is not None:
            _feedback().submit(
                FeedbackRequest(
                    target_ulid=flag_id,
                    decision=decision,
                    reason=body.resolution_note or f"flag {body.status.value} via tracker",
                    analyst_id=body.analyst_id,
                    deal_id=deal_id,
                    rule_id=body.rule_id,
                    rule_version=body.rule_version,
                    rejection_reason=body.rejection_reason,
                )
            )
        return state

    @app.get("/deals/{deal_id}/flags", response_model=list[FlagState])
    async def list_flags(
        deal_id: str,
        status: Annotated[FlagStatus | None, Query()] = None,
        assignee: Annotated[str | None, Query()] = None,
    ) -> list[FlagState]:
        return _flags().list(deal_id, status=status, assignee=assignee)

    @app.post("/audit/export", response_model=ExportResponse)
    async def export_audit(
        deal_id: Annotated[str, Query(description="Deal ULID to export the trail for.")],
    ) -> ExportResponse:
        payload = _exporter().export(deal_id)
        return ExportResponse(
            deal_id=payload["deal_id"],
            schema_version=payload["schema_version"],
            exported_at=payload["exported_at"],
            count=payload["count"],
            signature=payload["signature"],
            signed_by=payload["signed_by"],
            download_url=f"/audit/export/{deal_id}/download",
        )

    @app.get("/audit/export/{deal_id}/download")
    async def download_export(deal_id: str) -> Response:
        payload = _exporter().export(deal_id)
        body = _exporter_canonical_json(payload)
        return Response(
            content=body,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="audit-{deal_id}.json"',
                "X-Audit-Signature": payload["signature"],
            },
        )

    @app.post("/anonymise", response_model=AnonymiseResponse)
    async def anonymise(body: AnonymiseRequest) -> AnonymiseResponse:
        return _anonymiser().anonymise(body)

    @app.post("/feedback", response_model=FeedbackRecord, status_code=201)
    async def post_feedback(body: FeedbackRequest) -> FeedbackRecord:
        return _feedback().submit(body)

    @app.get("/feedback", response_model=list[FeedbackRecord])
    async def list_feedback(
        deal_id: Annotated[str | None, Query()] = None,
        rule_id: Annotated[str | None, Query()] = None,
        status: Annotated[str | None, Query()] = None,
    ) -> list[FeedbackRecord]:
        if status == "pending":
            return _feedback().pending(deal_id=deal_id)
        return _feedback().all(deal_id=deal_id, rule_id=rule_id)

    @app.get("/feedback/pending", response_model=list[FeedbackRecord])
    async def pending_feedback(
        deal_id: Annotated[str | None, Query()] = None,
    ) -> list[FeedbackRecord]:
        return _feedback().pending(deal_id=deal_id)

    return app


def _exporter_canonical_json(payload: dict[str, Any]) -> bytes:
    import json

    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("AUDIT_PORT", "8087")))
