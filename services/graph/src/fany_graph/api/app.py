"""FastAPI application for the graph service (AGENTS_02).

Exposes:
    POST /ifrs/normalise       IFRS normalisation (deterministic → fuzzy → LLM).
    POST /graph/entities       Strict-schema graph write (used by AGENTS_03).
    GET  /graph/query          Server-side graph read for the BFF (AGENTS_10).
    GET  /healthz  /readyz     Liveness + readiness.

AGENTS_03 surface (mounted on the same graph service):
    POST /extraction/run          Trigger extraction + linking for a deal.
    GET  /extraction/runs/{run_id} Progress + counts for a run.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import UTC
from typing import Annotated, Any, cast

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from fany_graph.extraction.models import LINKER_RELATIONS
from fany_graph.qa import (
    QAAnswer,
    RetrievedChunk,
    Retriever,
    Synthesizer,
    answer_question,
)
from fany_graph.registry import GraphRegistry
from fany_graph.run import (
    DocumentRecord,
    ExtractionPipeline,
    RunTracker,
    get_run_tracker,
)
from fany_graph.schema import SCHEMA_VERSION, STATEMENT_KINDS, NodeLabel

log = logging.getLogger("fany_graph.api")

# --------------------------------------------------------------------------- models


def _qa_request_kind(question: str) -> str:
    """Coverage-map kind for a not-found Q&A (AGENTS_30.4), e.g.
    ``qa:covenant_headroom_2025``. Unknown kinds render on the request list
    under the generic "complete the data room" rationale."""
    # DocumentChecklist.kind is VARCHAR(32); 'qa:' + 29 fits exactly (a longer
    # value makes Postgres reject the row and the loop silently never records).
    slug = re.sub(r"[^a-z0-9]+", "_", question.lower()).strip("_")
    return "qa:" + (slug[:29].rstrip("_") or "unanswered")


class QARequest(BaseModel):
    """Body for ``POST /deals/{deal_id}/qa`` (AGENTS_21)."""

    question: str = Field(..., min_length=1)


class IFRSRequest(BaseModel):
    reported_label: str = Field(..., description="Reported line-item label.")
    jurisdiction: str = Field(..., description="ISO-ish code: FR, DE, EN, IT, ES, NL.")
    statement: str = Field(
        ..., description="Statement kind: bs, pl, cf, notes, md&a, external_signal."
    )


class IFRSResponse(BaseModel):
    reported_label: str
    jurisdiction: str
    statement: str
    canonical_ifrs: str | None
    confidence: float
    rule_id: str | None
    status: str
    via: str
    ifrs_mapping_version: str


class WriteEntityRequest(BaseModel):
    label: str = Field(
        ..., description=f"Node label; one of {[label.value for label in NodeLabel]}."
    )
    ulid: str | None = Field(
        default=None, description="Optional ULID; auto-generated when omitted."
    )
    deal_id: str | None = None
    name: str | None = None
    value: float | None = None
    currency: str | None = None
    statement_kind: str | None = None
    canonical_ifrs: str | None = None
    reported_label: str | None = None
    ifrs_confidence: float | None = None
    ifrs_rule_id: str | None = None
    jurisdiction: str | None = None
    source_document_ulid: str | None = None
    page: int | None = None
    bbox: list[float] | None = None
    extractor_version: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class WriteEntityResponse(BaseModel):
    ulid: str
    label: str
    created: bool
    schema_version: str


class ExtractionRunRequest(BaseModel):
    deal_id: str | None = Field(
        default=None, description="Deal ULID whose ingested documents to extract."
    )
    jurisdiction: str = Field(default="EN", description="ISO-ish code: FR, DE, EN, IT, ES, NL.")
    documents: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional inline Docling payloads to extract (tests/fixtures). "
        "When omitted the loader fetches the deal's ingested documents.",
    )


class ExtractionRunResponse(BaseModel):
    deal_id: str
    run_id: str
    status: str
    documents: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)


class ExtractionRunProgress(BaseModel):
    run_id: str
    deal_id: str
    status: str
    started_at: str
    finished_at: str | None
    documents: int
    counts: dict[str, int]
    nodes_written: int
    edges_written: int
    errors: list[str]
    extra: dict[str, Any]


class QueryResponse(BaseModel):
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    count: int
    total: int
    depth: int
    limit: int
    offset: int


# --------------------------------------------------------------------------- helpers


def _dependency_ready() -> bool:
    """Readiness = FalkorDB reachable (when configured) or memory store up.

    The service boots with an in-memory store when FalkorDB is unavailable so
    the API surface stays testable; readiness only flips to False when a live
    FalkorDB is configured but unreachable.
    """
    falkordb_url = os.environ.get("FALKORDB_URL", "")
    if not falkordb_url:
        return True
    import socket
    from urllib.parse import urlparse

    parsed = urlparse(falkordb_url)
    if not parsed.hostname or not parsed.port:
        return True
    try:
        with socket.create_connection((parsed.hostname, parsed.port), timeout=1.0):
            return True
    except OSError:
        return False


def _build_registry() -> GraphRegistry:
    """Construct the registry from settings (lazy FalkorDB)."""
    from fany_config import get_settings

    settings = get_settings()
    from fany_graph.store import build_store

    store = build_store(falkordb_url=settings.falkordb_url)
    return GraphRegistry(store=store)


def create_app(
    registry: GraphRegistry | None = None,
    *,
    qa_retrieve: Any | None = None,
    qa_synthesize: Any | None = None,
) -> FastAPI:
    from fany_obs import LLMCostTracker, build_health_app, mount_llm_metrics

    base = build_health_app("graph", ready_fn=_dependency_ready)
    app = base
    app.state.registry = registry
    # AGENTS_21 Deal Q&A. Retrieval/synthesis are injected so the endpoint is
    # hermetically testable; the defaults are honest — no retriever wired means
    # "not found in the data room" rather than a fabricated answer.
    app.state.qa_retrieve = qa_retrieve
    app.state.qa_synthesize = qa_synthesize
    # Persist the Q&A transcript to postgres when GRAPH_DATABASE_URL is set
    # (Fable review P0 #1: the deal conversation must survive a restart);
    # in-memory otherwise. Dedicated env var keeps hermetic tests in-memory.
    from fany_graph.qa_history import get_qa_history_store

    app.state.qa_history = get_qa_history_store(os.environ.get("GRAPH_DATABASE_URL"))
    app.state.qa_audit = []  # in-process audit envelopes (EU AI Act Art. 13)
    # FULL_REVIEW_1 D3: mount /metrics/llm so the linker's LLM judgment spend
    # is observable. In-process tracker in dev; production wires a
    # postgres-backed tracker via fany_llm.set_tracker.
    try:
        mount_llm_metrics(app, LLMCostTracker())
    except Exception:  # pragma: no cover - mount must never break boot
        pass

    def _reg() -> GraphRegistry:
        if app.state.registry is None:
            app.state.registry = _build_registry()
        return app.state.registry  # type: ignore[no-any-return]

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "graph", "schema_version": SCHEMA_VERSION}

    # ----------------------------------------------------- deal Q&A (AGENTS_21)

    def _build_default_retriever() -> Any | None:
        """Bind the real retriever to the vector store + embedder when present.

        Memoised on ``app.state``: the embedder + retriever are stateless per
        request, so build once and reuse rather than reconstructing a
        ``LocalHashEmbedder`` on every ``/qa`` call.
        """
        cached = getattr(app.state, "_qa_default_retriever", None)
        if cached is not None:
            return cached
        vector_store = getattr(app.state, "vector_store", None)
        if vector_store is None:
            return None
        from fany_graph.linker.embeddings import LocalHashEmbedder
        from fany_graph.qa import VectorStoreRetriever

        embedder = getattr(app.state, "qa_embedder", None) or LocalHashEmbedder()
        reg = _reg()
        retriever = VectorStoreRetriever(embedder, vector_store, reg.store.get_node)
        app.state._qa_default_retriever = retriever
        return retriever

    def _build_default_synthesizer() -> Any | None:
        """P1 #10: LLM answer synthesis when the judgment model is configured.

        Gated on ``LLM_JUDGMENT_OPENAI_MODEL`` (the fany_llm router's own env
        var for the category) so dev/hermetic environments keep the honest
        extractive default. Memoised: ``last_model`` is per-call state read
        immediately after the call, and the endpoint is synchronous.
        """
        cached = getattr(app.state, "_qa_default_synthesizer", None)
        if cached is not None:
            return cached
        if not os.environ.get("LLM_JUDGMENT_OPENAI_MODEL"):
            return None
        from fany_graph.qa import LLMSynthesizer

        synth = LLMSynthesizer()
        app.state._qa_default_synthesizer = synth
        return synth

    def _default_qa_audit_sink(envelope: dict[str, Any]) -> None:
        """Persist the Q&A envelope to the audit service (EU AI Act Art. 13).

        Best-effort POST of a proper ``AuditEvent`` to ``AUDIT_BASE_URL``; when
        the service is unset/unreachable the in-process record is still kept so
        dev stays hermetic.
        """
        base = os.environ.get("AUDIT_BASE_URL")
        if not base:
            return
        from datetime import datetime

        event = {
            "ts": datetime.now(UTC).isoformat(),
            "event": "deal.qa",
            "actor": "graph",
            "deal_id": envelope["deal_id"],
            "confidence": envelope["confidence"],
            "source_refs": [c["document_id"] for c in envelope["citations"]],
            "extra": {
                "question": envelope["question"],
                "answer": envelope["answer"],
                "model": envelope["model"],
                "found": envelope["found"],
                "citations": envelope["citations"],
            },
        }
        httpx.post(f"{base}/audit/events", json={"event": event}, timeout=5.0)

    def _default_coverage_sink(deal_id: str, question: str) -> None:
        """AGENTS_30.4: a not-found Q&A becomes a requested-not-received row on
        the deal's coverage map, so the document request list picks it up.

        Best-effort POST to ``INGESTION_BASE_URL``; unset/unreachable keeps dev
        hermetic and the answer is never blocked on it.
        """
        base = os.environ.get("INGESTION_BASE_URL")
        if not base:
            return
        httpx.post(
            f"{base}/documents/{deal_id}/coverage/request",
            json={"kind": _qa_request_kind(question)},
            timeout=5.0,
        )

    def _swallow(fn: Any, *args: Any) -> None:
        """Run a best-effort sink; its failure must never surface anywhere."""
        try:
            fn(*args)
        except Exception:  # pragma: no cover - best-effort by contract
            pass

    def _emit_qa_audit(
        deal_id: str, answer: QAAnswer, synthesize: Any, background: BackgroundTasks
    ) -> None:
        # Record the model that actually ran, not a hardcoded string: the
        # unwired default synthesizer just stitches quotes (no LLM), so calling
        # it "judgment" would be a lie in a compliance record. An LLM-backed
        # synthesizer reports itself via ``last_model`` ("judgment", or
        # "extractive-quotes" when its fallback fired).
        model = getattr(app.state, "qa_model", None)
        if model is None and answer.found:
            model = getattr(synthesize, "last_model", None)
        if model is None:
            model = "extractive-quotes" if app.state.qa_synthesize is None else "custom"
        envelope = {
            "event": "deal.qa",
            "deal_id": deal_id,
            "question": answer.question,
            "answer": answer.answer,
            "citations": [c.model_dump(mode="json") for c in answer.citations],
            "confidence": answer.confidence,
            "found": answer.found,
            "model": model,
            # P1 #10: the synthesis prompt is versioned into the envelope so a
            # compliance reviewer can tie the answer to the exact prompt.
            "prompt_version": getattr(synthesize, "prompt_version", None),
        }
        sink = getattr(app.state, "qa_audit_sink", None) or _default_qa_audit_sink
        # Off the event loop: the default sink is a blocking httpx.post (up to
        # 5s); as a background task it runs in a threadpool after the response.
        background.add_task(_swallow, sink, envelope)
        # Always keep an in-process record so the trail is queryable in dev.
        app.state.qa_audit.append(envelope)

    @app.post("/deals/{deal_id}/qa", response_model=QAAnswer)
    async def deal_qa(deal_id: str, body: QARequest, background: BackgroundTasks) -> QAAnswer:
        """Answer a plain-language question over the deal's documents.

        Hard rule: no citation, no claim. Retrieval is deal-scoped, so a question
        on this deal is physically unable to surface another deal's chunks. Every
        exchange is appended to the deal's audit-visible Q&A history.
        """

        def _default_retrieve(question: str, deal: str) -> list[RetrievedChunk]:
            return []  # honest: unwired retrieval says "not found"

        def _default_synthesize(question: str, chunks: list[RetrievedChunk]) -> str:
            return " ".join(c.quote or "" for c in chunks if c.quote)

        retrieve = cast(
            Retriever, app.state.qa_retrieve or _build_default_retriever() or _default_retrieve
        )
        synthesize = cast(
            Synthesizer,
            app.state.qa_synthesize or _build_default_synthesizer() or _default_synthesize,
        )
        answer = answer_question(body.question, deal_id, retrieve=retrieve, synthesize=synthesize)
        app.state.qa_history.add(deal_id, answer)
        # AGENTS_21: every Q&A emits an audit envelope (question, answer,
        # citations, model, prompt version) — EU AI Act Art. 13 gold, and it
        # accumulates into the data moat.
        _emit_qa_audit(deal_id, answer, synthesize, background)
        if not answer.found:
            # AGENTS_30.4: close the loop — the unanswerable question lands on
            # the coverage map as a requested-not-received candidate. Runs as a
            # background task so the blocking POST never stalls the event loop.
            coverage_sink = getattr(app.state, "qa_coverage_sink", None) or _default_coverage_sink
            background.add_task(_swallow, coverage_sink, deal_id, answer.question)
        return answer

    @app.get("/deals/{deal_id}/qa/history", response_model=list[QAAnswer])
    async def deal_qa_history(deal_id: str) -> list[QAAnswer]:
        return app.state.qa_history.list(deal_id)  # type: ignore[no-any-return]

    @app.get("/schema")
    async def schema() -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "node_labels": [label.value for label in NodeLabel],
            "statement_kinds": list(STATEMENT_KINDS),
            "edge_types": [
                "REPORTS",
                "CONTAINS",
                "QUALIFIES",
                "CONTRADICTS",
                "EXPLAINS",
                "ADJUSTED_TO",
                "SOURCED_FROM",
                "REFERS_TO",
            ],
        }

    @app.post("/ifrs/normalise", response_model=IFRSResponse)
    async def ifrs_normalise(body: IFRSRequest) -> IFRSResponse:
        result = _reg().normalise_ifrs(body.reported_label, body.jurisdiction, body.statement)
        return IFRSResponse(**result.to_dict())

    @app.get("/ifrs/coverage")
    async def ifrs_coverage() -> dict[str, Any]:
        """FULL_REVIEW_1 C4: deterministic/fuzzy/llm/pending_review split.

        Reports, over the process lifetime, what fraction of reported labels
        normalised deterministically vs. via LLM vs. pending_review. Turns the
        PRD's "months of work" IFRS mapping into a measurable burn-down the
        admin panel's LLM-providers view can surface.
        """
        from fany_graph.ifrs.coverage import coverage_report

        return coverage_report()

    @app.post("/graph/entities", response_model=WriteEntityResponse)
    async def write_entity(body: WriteEntityRequest, response: Response) -> WriteEntityResponse:
        payload: dict[str, Any] = {"label": body.label}
        for field_name in WriteEntityRequest.model_fields:
            if field_name in {"label"}:
                continue
            value = getattr(body, field_name)
            if value is None:
                continue
            if field_name == "bbox" and isinstance(value, list):
                payload[field_name] = tuple(value)
            else:
                payload[field_name] = value
        try:
            node, created = _reg().write_entity(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        response.status_code = 201 if created else 200
        return WriteEntityResponse(
            ulid=node.ulid,
            label=node.label.value,
            created=created,
            schema_version=node.schema_version,
        )

    @app.get("/graph/query", response_model=QueryResponse)
    async def graph_query(
        deal_id: Annotated[str | None, "Filter by deal ULID"] = None,
        node_type: Annotated[str | None, "Filter by node label"] = None,
        depth: Annotated[int, "Traversal depth (max 5)"] = 1,
        limit: Annotated[int, "Page size (max 500)"] = 100,
        offset: Annotated[int, "Page offset"] = 0,
    ) -> QueryResponse:
        result = _reg().query(
            deal_id=deal_id,
            node_label=node_type,
            depth=depth,
            limit=limit,
            offset=offset,
        )
        return QueryResponse(**result)

    # ----------------------------------------------------------- AGENTS_03
    # Extraction + cross-document linker surface. The pipeline is injected via
    # ``app.state.pipeline`` (tests) or built lazily from settings on first use.

    def _pipeline() -> ExtractionPipeline:
        if getattr(app.state, "pipeline", None) is not None:
            return app.state.pipeline  # type: ignore[no-any-return]
        from pathlib import Path

        from fany_graph.ifrs import IFRSNormaliser

        registry = _reg()
        # Use the repo's IFRS data root (data/ifrs) so the API resolves the
        # same mappings as the test suite when no FANY_IFRS_DATA_ROOT is set.
        data_root = Path(__file__).resolve().parents[5] / "data" / "ifrs"
        ifrs = IFRSNormaliser(data_root=data_root)
        tracker = getattr(app.state, "run_tracker", None) or get_run_tracker()
        # FULL_REVIEW_1 C1: wire the shared VectorStore into the pipeline so the
        # linker persists + retrieves embeddings from pgvector (production) or
        # the in-memory backend (dev). Built lazily from env so the service boots
        # without a live postgres; the opt-in (FANY_USE_VECTOR_STORE=1) keeps the
        # hermetic default unchanged.
        from fany_graph.store.vector import build_vector_store

        vector_store = getattr(app.state, "vector_store", None)
        if vector_store is None:
            import os

            # ponytail: vector store ON by default (set FANY_USE_VECTOR_STORE=0 to disable)
            if os.environ.get("FANY_USE_VECTOR_STORE", "1") != "0":
                dsn = os.environ.get("FANY_VECTOR_STORE_DSN") or os.environ.get("POSTGRES_DSN")
                vector_store = build_vector_store(dsn=dsn, use_memory=not dsn)
        return ExtractionPipeline(
            registry=registry,
            ifrs=ifrs,
            loader=getattr(app.state, "document_loader", None) or _HttpDocumentLoader(),
            tracker=tracker,
            vector_store=vector_store,
        )

    @app.post("/extraction/run", response_model=ExtractionRunResponse, status_code=202)
    async def extraction_run(
        body: ExtractionRunRequest,
        deal_id_query: Annotated[str | None, "Deal ULID (resumability query form)"] = None,
        run_id: Annotated[str | None, "Resume a prior run by its run_id"] = None,
    ) -> ExtractionRunResponse:
        pipeline = _pipeline()
        deal_id = body.deal_id or deal_id_query or ""
        if not deal_id:
            raise HTTPException(422, "deal_id is required (body or ?deal_id=)")
        records: list[DocumentRecord] | None = None
        if body.documents is not None:
            records = [
                DocumentRecord(
                    document_ulid=str(doc.get("document_ulid") or doc.get("ulid") or ""),
                    deal_id=deal_id,
                    kind=str(doc.get("kind") or "other"),
                    jurisdiction=str(doc.get("jurisdiction") or body.jurisdiction),
                    payload=dict(doc.get("payload") or doc.get("extraction") or doc),
                )
                for doc in body.documents
            ]
        progress = pipeline.run(deal_id, documents=records, run_id=run_id)
        data = progress.to_dict()
        return ExtractionRunResponse(
            deal_id=progress.deal_id,
            run_id=progress.run_id,
            status=progress.status,
            documents=data["documents"],
            counts=data["counts"],
            errors=data["errors"],
        )

    @app.get("/extraction/runs/{run_id}", response_model=ExtractionRunProgress)
    async def extraction_run_status(run_id: str) -> ExtractionRunProgress:
        tracker: RunTracker = getattr(app.state, "run_tracker", None) or get_run_tracker()
        progress = tracker.get(run_id)
        if progress is None:
            raise HTTPException(404, f"run {run_id} not found")
        data = progress.to_dict()
        return ExtractionRunProgress(
            run_id=data["run_id"],
            deal_id=data["deal_id"],
            status=data["status"],
            started_at=data["started_at"],
            finished_at=data["finished_at"],
            documents=data["documents"],
            counts=data["counts"],
            nodes_written=data["nodes_written"],
            edges_written=data["edges_written"],
            errors=data["errors"],
            extra=data["extra"],
        )

    @app.get("/extraction/relations")
    async def extraction_relations() -> dict[str, Any]:
        return {"relations": list(LINKER_RELATIONS)}

    return app


class _HttpDocumentLoader:
    """Loads Docling JSON from the ingestion service (AGENTS_01).

    Used when no in-memory loader is injected. The ingestion base URL comes
    from ``INGESTION_BASE_URL`` env (default ``http://ingestion:8081``). Each
    call hits ``GET /documents?deal_id=...`` then ``GET /documents/{id}/extraction``.
    Failures degrade to an empty document list so the run still completes with a
    recorded status rather than crashing the API.
    """

    def __init__(self, base_url: str | None = None) -> None:
        self._base_url = base_url or os.environ.get("INGESTION_BASE_URL", "http://ingestion:8081")

    def load_deal_documents(self, deal_id: str) -> list[dict[str, Any]]:
        import urllib.error
        import urllib.request

        url = f"{self._base_url}/documents?deal_id={deal_id}"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                import json

                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("document list for deal %s failed: %s", deal_id, exc)
            return []
        docs = data.get("documents", []) if isinstance(data, dict) else []
        return [
            {
                "document_ulid": d.get("ulid"),
                "deal_id": d.get("deal_id", deal_id),
                "kind": d.get("effective_kind") or d.get("kind", "other"),
                "status": d.get("status") or d.get("lifecycle_status"),
                "filename": d.get("filename"),
                "payload": self.load_document(str(d.get("ulid"))),
            }
            for d in docs
            if d.get("ulid")
        ]

    def load_document(self, document_ulid: str) -> dict[str, Any]:
        import json
        import urllib.error
        import urllib.request

        url = f"{self._base_url}/documents/{document_ulid}/extraction"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            # 404 here means async extraction has not landed yet; log it so
            # a 0-LineItem run is traceable instead of silently empty.
            log.warning("extraction payload for %s unavailable: %s", document_ulid, exc)
            return {}
        return data if isinstance(data, dict) else {}


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("GRAPH_PORT", "8082")))
