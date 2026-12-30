"""Extraction run pipeline + run tracker (AGENTS_03).

Orchestrates the full extraction + linking pipeline for one deal:

    1. Load every ``ingested`` document for the deal (Docling JSON payloads
       supplied by AGENTS_01) and run the extractors (statement, footnote,
       management, external).
    2. Write each extracted entity to the graph via
       :meth:`GraphRegistry.write_extracted` (idempotent on
       ``(source_ulid, page, label)``) plus a SourceDocument node + SOURCED_FROM
       edges so every extracted node has provenance.
    3. Run the LangGraph linker (:class:`LinkerGraph`) to establish
       QUALIFIES | CONTRADICTS | EXPLAINS edges.

A :class:`RunTracker` records per-run progress + counts and supports a
``status`` query used by ``GET /extraction/runs/{run_id}``. The linker runs
with a LangGraph checkpointer (SQLite by default) so a killed run resumes from
the last checkpoint without re-writing existing nodes (resumability success
criterion).
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from fany_config import new_id

from fany_graph.extraction.footnote import (
    extract_disclosures,
    extract_footnotes,
)
from fany_graph.extraction.management import extract_management
from fany_graph.extraction.models import (
    EXTRACTED_LABELS,
    ExtractionOutput,
)
from fany_graph.extraction.statement import to_extraction_output
from fany_graph.ids import deterministic_id
from fany_graph.ifrs import IFRSNormaliser
from fany_graph.linker.graph import LinkerGraph
from fany_graph.registry import GraphRegistry
from fany_graph.schema import EdgeType, NodeLabel

log = logging.getLogger("fany_graph.run")

#: Extractor version recorded on every node (AGENTS_03 provenance).
EXTRACTOR_VERSION = "fany-extract-0.2"


class DocumentLoader(Protocol):
    """Loads Docling JSON payloads for the documents of a deal.

    AGENTS_01 owns the storage; this protocol decouples the run pipeline from
    the ingestion HTTP client so tests inject in-memory fixtures.
    """

    def load_deal_documents(self, deal_id: str) -> list[dict[str, Any]]: ...

    def load_document(self, document_ulid: str) -> dict[str, Any]: ...


@dataclass
class DocumentRecord:
    """One document's metadata + Docling payload, as supplied to the pipeline."""

    document_ulid: str
    deal_id: str | None
    kind: str
    jurisdiction: str
    payload: dict[str, Any]
    status: str | None = None
    filename: str | None = None


@dataclass
class RunProgress:
    """Per-run progress + counts (returned by ``GET /extraction/runs/{run_id}``)."""

    run_id: str
    deal_id: str
    status: str  # "running" | "extracted" | "linked" | "completed" | "failed"
    started_at: str
    finished_at: str | None = None
    documents: int = 0
    line_items: int = 0
    footnotes: int = 0
    disclosures: int = 0
    management: int = 0
    external_signals: int = 0
    nodes_written: int = 0
    edges_written: int = 0
    errors: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "deal_id": self.deal_id,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "documents": self.documents,
            "counts": {
                "line_items": self.line_items,
                "footnotes": self.footnotes,
                "disclosures": self.disclosures,
                "management": self.management,
                "external_signals": self.external_signals,
            },
            "nodes_written": self.nodes_written,
            "edges_written": self.edges_written,
            "errors": list(self.errors),
            "extra": dict(self.extra),
        }


class RunTracker:
    """In-memory registry of extraction runs.

    Thread-safe so concurrent ``POST /extraction/run`` calls (and a background
    worker) can update runs without races. A future iteration can persist this
    to postgres; the contract is the :class:`RunProgress` dict returned by
    :meth:`get`.
    """

    def __init__(self) -> None:
        self._runs: dict[str, RunProgress] = {}
        self._lock = threading.Lock()

    def start(self, run_id: str, deal_id: str) -> RunProgress:
        progress = RunProgress(
            run_id=run_id,
            deal_id=deal_id,
            status="running",
            started_at=datetime.now(UTC).isoformat(),
        )
        with self._lock:
            self._runs[run_id] = progress
        return progress

    def get(self, run_id: str) -> RunProgress | None:
        with self._lock:
            return self._runs.get(run_id)

    def update(self, run_id: str, **fields: Any) -> RunProgress | None:
        with self._lock:
            progress = self._runs.get(run_id)
            if progress is None:
                return None
            for key, value in fields.items():
                if hasattr(progress, key):
                    setattr(progress, key, value)
            return progress

    def finish(self, run_id: str, status: str) -> RunProgress | None:
        return self.update(
            run_id,
            status=status,
            finished_at=datetime.now(UTC).isoformat(),
        )

    def all_runs(self) -> list[RunProgress]:
        with self._lock:
            return list(self._runs.values())


# Module-level singleton used by the FastAPI app when no tracker is injected.
_default_tracker: RunTracker | None = None


def get_run_tracker() -> RunTracker:
    global _default_tracker
    if _default_tracker is None:
        _default_tracker = RunTracker()
    return _default_tracker


def _redis_supports_checkpointer(url: str) -> bool:
    """Probe whether the Redis at ``url`` supports LangGraph checkpointing.

    ``langgraph-checkpoint-redis`` requires the RedisJSON + RediSearch
    modules (``JSON.SET`` / ``FT.*``). The dev ``redis:7-alpine`` container
    and FalkorDB both speak RESP but lack RedisJSON, so ``RedisSaver`` would
    construct lazily and then fail mid-``put``. We probe with a throwaway
    ``JSON.SET`` so the linker adopts Redis only when it can actually
    checkpoint; otherwise it falls back to sqlite (AGENTS_03: "LangGraph
    checkpointing to Redis ... resumable on failure" -- Redis in production,
    sqlite in hermetic dev/CI).
    """
    try:
        import redis
    except ImportError:  # pragma: no cover - redis is a workspace dep
        return False
    try:
        client = redis.Redis.from_url(url, decode_responses=True)
        probe_key = f"fany:probe:{os.getpid()}:{int(time.time() * 1000)}"
        json_client: Any = client.json()  # type: ignore[no-untyped-call]
        json_client.set(probe_key, "$", {"ok": True})
        client.delete(probe_key)
        client.close()
        return True
    except Exception as exc:
        log.debug("redis checkpoint probe failed (%s); using sqlite fallback", exc)
        return False


def _build_checkpointer(redis_url: str | None = None) -> Any:
    """Build a LangGraph checkpointer for resumable linker runs.

    AGENTS_03 implementation note: "LangGraph checkpointing to Redis
    (deer-flow harness state) -- resumable on failure." Redis is the
    production backend (shares the deer-flow harness state); SQLite is the
    hermetic dev/CI fallback when Redis is not configured or lacks the
    RedisJSON module the saver needs, so the linker always resumes from the
    last checkpoint.
    """
    url = redis_url or os.environ.get("REDIS_URL", "") or os.environ.get("FANY_REDIS_URL", "")
    if url and _redis_supports_checkpointer(url):
        try:
            from langgraph.checkpoint.redis import RedisSaver

            return RedisSaver(redis_url=url)
        except Exception as exc:
            log.warning("Redis checkpoint unavailable (%s); using sqlite fallback", exc)
    return _build_sqlite_checkpointer()


def _build_sqlite_checkpointer(path: str | None = None) -> Any:
    """Build a LangGraph SqliteSaver for resumable linker runs (dev/CI).

    Kept as an explicit entry point for tests that want a hermetic,
    in-process checkpointer without touching Redis. Production builds the
    Redis-backed saver via :func:`_build_checkpointer`.
    """
    from langgraph.checkpoint.sqlite import SqliteSaver

    if path is None:
        checkpoint_dir = os.environ.get("FANY_CHECKPOINT_DIR", "")
        if checkpoint_dir:
            os.makedirs(checkpoint_dir, exist_ok=True)
            path = os.path.join(checkpoint_dir, "fany-linker.sqlite")
        else:
            path = ":memory:"
    conn = sqlite3.connect(path, check_same_thread=False)
    return SqliteSaver(conn)


@dataclass
class ExtractionPipeline:
    """Runs extraction + linking for one deal.

    Dependencies are injected so tests stay hermetic:
      - ``registry``: AGENTS_02 graph write/read API (in-memory in tests).
      - ``ifrs``: AGENTS_02 IFRS normaliser.
      - ``loader``: AGENTS_01 Docling JSON loader (fixtures in tests).
      - ``judgment_fn`` / ``embedder`` / ``checkpointer``: linker deps.
    """

    registry: GraphRegistry
    ifrs: IFRSNormaliser
    loader: DocumentLoader
    tracker: RunTracker = field(default_factory=get_run_tracker)
    judgment_fn: Any | None = None
    embedder: Any | None = None
    use_cohere: bool | None = None
    checkpointer: Any | None = None
    vector_store: Any | None = None
    extractor_version: str = EXTRACTOR_VERSION

    # ----------------------------------------------------------- entry point
    def run(
        self,
        deal_id: str,
        *,
        documents: list[DocumentRecord] | None = None,
        run_id: str | None = None,
    ) -> RunProgress:
        """Run extraction + linking for a deal; return the run progress.

        ``documents`` lets tests inject in-memory Docling payloads directly;
        when omitted the loader is queried for the deal's ``ingested`` docs.
        """
        run_id = run_id or str(new_id())
        progress = self.tracker.start(run_id, deal_id)
        try:
            records = documents if documents is not None else self._load_documents(deal_id)
            progress = self.tracker.update(run_id, documents=len(records)) or progress
            outputs: list[ExtractionOutput] = []
            for record in records:
                output = self._extract_document(record)
                outputs.append(output)
                # Never silent: a document that yields no LineItems (payload
                # not extracted yet, no tables/text, workbook-only payload)
                # is recorded per document so the run failure is diagnosable
                # from progress.errors instead of a bare 0-LineItem slice.
                if not output.line_items:
                    payload = record.payload or {}
                    reason = (
                        "empty extraction payload (document not extracted yet?)"
                        if not payload
                        else "workbook payload (reconciliation only, no statement tables)"
                        if payload.get("reconciliation") is not None and not payload.get("tables")
                        else "no statement rows parsed "
                        f"(tables={len(payload.get('tables') or [])}, "
                        f"text_blocks={len(payload.get('text_blocks') or [])})"
                    )
                    message = (
                        f"document {record.document_ulid} "
                        f"({record.filename or record.kind}, kind={record.kind}, "
                        f"status={record.status}): 0 line items — {reason}"
                    )
                    log.warning("extraction run %s: %s", run_id, message)
                    progress = (
                        self.tracker.update(run_id, errors=[*progress.errors, message]) or progress
                    )
                progress = self._write_extraction(record, output, progress)
            progress = (
                self.tracker.update(
                    run_id,
                    status="extracted",
                    line_items=sum(o.counts()["line_items"] for o in outputs),
                    footnotes=sum(o.counts()["footnotes"] for o in outputs),
                    disclosures=sum(o.counts()["disclosures"] for o in outputs),
                    management=sum(o.counts()["management"] for o in outputs),
                    external_signals=sum(o.counts()["external_signals"] for o in outputs),
                )
                or progress
            )
            edges = self._run_linker(deal_id, run_id, records)
            progress = (
                self.tracker.update(
                    run_id,
                    status="linked",
                    edges_written=edges,
                )
                or progress
            )
            progress = self.tracker.finish(run_id, "completed") or progress
        except Exception as exc:
            log.exception("extraction run %s failed", run_id)
            progress = self.tracker.update(run_id, errors=[str(exc)]) or progress
            self.tracker.finish(run_id, "failed")
            raise
        return progress

    # ----------------------------------------------------------- internals
    def _load_documents(self, deal_id: str) -> list[DocumentRecord]:
        docs = self.loader.load_deal_documents(deal_id)
        records: list[DocumentRecord] = []
        for doc in docs:
            ulid = str(doc.get("document_ulid") or doc.get("ulid") or "")
            if not ulid:
                continue
            payload = doc.get("payload") or doc.get("extraction") or self.loader.load_document(ulid)
            records.append(
                DocumentRecord(
                    document_ulid=ulid,
                    deal_id=str(doc.get("deal_id") or deal_id),
                    kind=str(doc.get("effective_kind") or doc.get("kind") or "other"),
                    jurisdiction=str(doc.get("jurisdiction") or "EN"),
                    payload=payload,
                    status=doc.get("status") or doc.get("lifecycle_status"),
                    filename=doc.get("filename"),
                )
            )
        return records

    def _extract_document(self, record: DocumentRecord) -> ExtractionOutput:
        """Run all extractors for one document into an ExtractionOutput."""
        output = to_extraction_output(
            record.payload,
            document_ulid=record.document_ulid,
            deal_id=record.deal_id,
            jurisdiction=record.jurisdiction,
            ifrs=self.ifrs,
        )
        output.footnotes = extract_footnotes(
            record.payload,
            document_ulid=record.document_ulid,
            line_items=output.line_items,
        )
        output.disclosures = extract_disclosures(
            record.payload,
            document_ulid=record.document_ulid,
            line_items=output.line_items,
        )
        output.management = extract_management(
            record.payload,
            document_ulid=record.document_ulid,
            line_items=output.line_items,
        )
        if record.kind == "news":
            from fany_graph.extraction.external import extract_external_signal

            signal = extract_external_signal(
                record.payload,
                document_ulid=record.document_ulid,
                line_items=output.line_items,
                source=str(record.payload.get("extra", {}).get("source", "news")),
                url=record.payload.get("extra", {}).get("url"),
            )
            if signal is not None:
                output.external_signals.append(signal)
        return output

    def _write_extraction(
        self, record: DocumentRecord, output: ExtractionOutput, progress: RunProgress
    ) -> RunProgress:
        """Write the SourceDocument anchor + extracted nodes + SOURCED_FROM edges."""
        source_node, _ = self.registry.write_entity(
            {
                "label": NodeLabel.SOURCE_DOCUMENT,
                "deal_id": record.deal_id,
                "name": record.document_ulid,
                # Deterministic ULID so a resumed run re-uses the same
                # SourceDocument anchor (idempotent on document_ulid).
                "ulid": deterministic_id(
                    source=record.document_ulid,
                    page=0,
                    label="SourceDocument",
                    canonical_ifrs=record.deal_id or "",
                ),
                "extra": {"kind": record.kind, "document_ulid": record.document_ulid},
            }
        )
        nodes_written = progress.nodes_written
        for entity in output.entities():
            payload = dict(entity)
            payload.setdefault("deal_id", record.deal_id)
            payload.setdefault("extractor_version", self.extractor_version)
            label = payload.get("label")
            if label in EXTRACTED_LABELS:
                node, created = self.registry.write_extracted(payload)
            else:
                node, created = self.registry.write_entity(payload)
            if created:
                nodes_written += 1
            # Connect every extracted node to its source document.
            try:
                self.registry.link(
                    source_node.ulid,
                    node.ulid,
                    EdgeType.SOURCED_FROM,
                )
            except Exception as exc:
                log.warning("SOURCED_FROM edge failed for %s: %s", node.ulid, exc)
        return self.tracker.update(progress.run_id, nodes_written=nodes_written) or progress

    def _run_linker(self, deal_id: str, run_id: str, records: list[DocumentRecord]) -> int:
        checkpointer = self.checkpointer
        if checkpointer is None:
            checkpointer = _build_checkpointer()
        linker = LinkerGraph(
            self.registry,
            embedder=self.embedder,
            judgment_fn=self.judgment_fn,
            use_cohere=self.use_cohere,
            checkpointer=checkpointer,
            vector_store=self.vector_store,
        )
        document_ulids = [r.document_ulid for r in records]
        state = linker.run(deal_id, run_id, document_ulids)
        written = state.get("written", [])
        return len(written)
