"""FastAPI application for the ingestion & document management service.

Exposes the AGENTS_01 surface:
    POST /documents                      upload + classify + extract
    GET  /documents/{id}                  metadata + signed URL
    GET  /documents/{id}/extraction      Docling JSON payload
    POST /documents/{id}/anonymise       Presidio (or mock) anonymisation
    POST /documents/{deal_id}/checklist  declare expected types
    PATCH /documents/{deal_id}/checklist/{type}  mark checklist status
    GET  /documents/{deal_id}/coverage   data-room coverage map
    GET  /documents/{deal_id}/readiness  DD M6 readiness + open items
    PATCH /documents/{id}/metadata       DD M6 inventory metadata (X-Actor-Id)
    GET  /data-room/providers            year-two placeholder (503)
    POST /data-room/connect              year-two placeholder (503)
    GET  /healthz  GET  /readyz          liveness + readiness
"""

from __future__ import annotations

import logging
import os
from typing import Annotated, Any

from fany_config import get_settings
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import RequestResponseEndpoint

from fany_ingestion.classifier import classify
from fany_ingestion.extractor import extract, payload_markdown
from fany_ingestion.models import DOCUMENT_KINDS
from fany_ingestion.presidio import anonymise as presidio_anonymise
from fany_ingestion.registry import DocumentRegistry, serialize_document
from fany_ingestion.tasks import enqueue_extraction as _enqueue_extraction

log = logging.getLogger("fany_ingestion.app")


def _get_client_ip(request: Request) -> str:
    """Extract client IP for rate limiting.

    Respects X-Forwarded-For when present (reverse proxy), falls back to
    direct client address. Takes the first X-Forwarded-For entry as the
    originating client.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def _rate_limit_decorator(app: FastAPI) -> None:
    """Configure per-IP rate limiting on upload endpoint.

    Q7: now default-on (was opt-in). Set INGESTION_RATE_LIMIT_ENABLED=0 to disable.
    Limit configurable via INGESTION_RATE_LIMIT_PER_MINUTE (default 10).
    """
    # ponytail: flipped default from "0" to "1" for Q7 rate limiting expansion
    enabled = os.environ.get("INGESTION_RATE_LIMIT_ENABLED", "1") == "1"
    if not enabled:
        return

    try:
        from slowapi import Limiter
    except ImportError:  # pragma: no cover - slowapi optional
        log.warning("INGESTION_RATE_LIMIT_ENABLED=1 but slowapi not installed")
        return

    limit_per_minute = int(os.environ.get("INGESTION_RATE_LIMIT_PER_MINUTE", "10"))

    if limit_per_minute <= 0:
        return

    from limits import RateLimitItemPerMinute

    limiter = Limiter(
        key_func=_get_client_ip,
        default_limits=[f"{limit_per_minute}/minute"],
        headers_enabled=True,
    )
    app.state.limiter = limiter
    rate_item = RateLimitItemPerMinute(limit_per_minute)

    @app.middleware("http")
    async def rate_limit_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.url.path == "/documents" and request.method == "POST":
            client_ip = _get_client_ip(request)
            # slowapi 0.1.10 has no ``Limiter.test``; the underlying limits
            # strategy is exposed as ``limiter.limiter``. ``hit`` records the
            # request and returns False once the per-minute window is exceeded.
            if not limiter.limiter.hit(rate_item, client_ip):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded"},
                    headers={"Retry-After": "60"},
                )
        return await call_next(request)


def _build_registry() -> DocumentRegistry:
    """Construct the registry from settings.

    Storage defaults to MinIO; tests inject a registry override via
    ``app.state.registry``.
    """
    settings = get_settings()
    from sqlalchemy import create_engine

    engine = create_engine(settings.postgres_dsn)
    from fany_ingestion.storage import MinIOStorage

    secure = settings.minio_endpoint.startswith("https://")
    endpoint = settings.minio_endpoint.removeprefix("https://").removeprefix("http://")
    storage = MinIOStorage(
        endpoint=endpoint,
        access_key=settings.minio_root_user,
        secret_key=settings.minio_root_password,
        bucket=os.environ.get("FANY_DOCUMENTS_BUCKET", "fany-documents"),
        secure=secure,
    )
    from fany_ingestion.events import EventPublisher

    events = EventPublisher(settings.redis_url)
    return DocumentRegistry(
        engine=engine,
        storage=storage,
        encryption_key=settings.document_encryption_key,
        events=events,
        bucket=os.environ.get("FANY_DOCUMENTS_BUCKET", "fany-documents"),
    )


def _dependency_ready() -> bool:
    """Readiness = postgres + MinIO + Redis reachable.

    Liveness (/healthz) only proves the process is up; readiness reflects the
    backing stores so the portal/router stops routing here during outages.
    """
    import socket
    from urllib.parse import urlparse

    from fany_config import get_settings

    try:
        settings = get_settings()
    except Exception:
        return False
    targets: list[tuple[str, int]] = []
    for url in (settings.postgres_dsn, settings.falkordb_url, settings.redis_url):
        parsed = urlparse(url)
        if parsed.hostname and parsed.port:
            targets.append((parsed.hostname, parsed.port))
    # MinIO endpoint is host:port (no scheme in some configs).
    minio = settings.minio_endpoint
    if "://" in minio:
        parsed = urlparse(minio)
        if parsed.hostname and parsed.port:
            targets.append((parsed.hostname, parsed.port))
    elif ":" in minio:
        host, _, port = minio.partition(":")
        targets.append((host, int(port)))

    def _tcp(host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return True
        except OSError:
            return False

    return all(_tcp(h, p) for h, p in targets)


def create_app(registry: DocumentRegistry | None = None) -> FastAPI:
    from fany_obs import LLMCostTracker, build_health_app, mount_llm_metrics

    base = build_health_app("ingestion", ready_fn=_dependency_ready)
    app = base
    app.state.registry = registry

    @app.exception_handler(PermissionError)
    async def _forbidden(request: Any, exc: PermissionError) -> Any:
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=403, content={"detail": str(exc)})

    # FULL_REVIEW_1 D3: mount /metrics/llm so IFRS-normaliser + extractor
    # fallback LLM spend is observable.
    try:
        mount_llm_metrics(app, LLMCostTracker())
    except Exception:  # pragma: no cover - mount must never break boot
        pass

    _rate_limit_decorator(app)

    @app.post("/recall/{org_id}", status_code=200)
    async def vendor_recall(org_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """Org-scoped vendor recall (AGENTS_29): surface prior deals on a target.

        Body ``{target_name, deal_id?}``. Returns the org's prior deals matching
        the target (before this one is registered); when ``deal_id`` is given
        the new deal is registered so future re-screens recall it. Strictly
        org-scoped — never returns another org's deals.
        """
        from fany_ingestion.vendor_recall import get_index

        target_name = body.get("target_name")
        if not target_name:
            raise HTTPException(422, "target_name is required")
        index = get_index()
        prior = index.recall(org_id, str(target_name))
        deal_id = body.get("deal_id")
        if deal_id:
            index.register(org_id, str(target_name), str(deal_id))
        return {"org_id": org_id, "target_name": target_name, "prior_deal_ids": prior}

    @app.get("/documents")
    async def list_documents(
        deal_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
        x_client_id: Annotated[str | None, Header(alias="X-Client-Id")] = None,
    ) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        limit = max(1, min(limit, 1000))
        offset = max(0, offset)
        with reg._sessionmaker() as session:
            from sqlalchemy import func, select

            from fany_ingestion.models import Document

            stmt = select(Document)
            count_stmt = select(func.count()).select_from(Document)
            if x_client_id:
                stmt = stmt.where(Document.client_id == x_client_id)
                count_stmt = count_stmt.where(Document.client_id == x_client_id)
            if deal_id:
                stmt = stmt.where(Document.deal_id == deal_id)
                count_stmt = count_stmt.where(Document.deal_id == deal_id)
            total = session.scalar(count_stmt) or 0
            rows = session.scalars(stmt.offset(offset).limit(limit)).all()
            return {
                "documents": [serialize_document(d) for d in rows],
                "total": total,
                "limit": limit,
                "offset": offset,
            }

    @app.delete("/documents/{document_ulid}", status_code=204)
    async def delete_document(document_ulid: str) -> Response:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        doc = reg.get_document(document_ulid)
        if doc is None:
            raise HTTPException(404, "document not found")
        reg.delete_document(document_ulid)
        return Response(status_code=204)

    @app.post("/documents", status_code=201)
    async def upload_document(
        file: Annotated[UploadFile, File()],
        client_id: Annotated[str, Header(alias="X-Client-Id")],
        deal_id: Annotated[str | None, Header(alias="X-Deal-Id")] = None,
    ) -> dict[str, Any]:
        # FULL_REVIEW_1 B4: upload size + MIME guard so a 2GB upload OOMs the
        # worker with 413 (not a crash) and a .exe "annual report" is rejected
        # with 415. The allow-list covers the PRD Layer 1 document types.
        content = await file.read()
        max_bytes = int(os.environ.get("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
        if len(content) > max_bytes:
            raise HTTPException(
                413,
                f"upload too large: {len(content)} bytes > {max_bytes} (MAX_UPLOAD_BYTES)",
            )
        mime = (file.content_type or "application/octet-stream").lower()
        allowed_prefixes = tuple(
            p.strip()
            for p in os.environ.get(
                "UPLOAD_MIME_ALLOWLIST",
                "application/pdf,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
                "application/vnd.ms-excel,application/msword,image/,text/plain",
            ).split(",")
            if p.strip()
        )
        if not any(mime.startswith(prefix) for prefix in allowed_prefixes):
            raise HTTPException(415, f"unsupported MIME type: {mime!r}")

        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()

        # FULL_REVIEW_1 B2: when ASYNC_EXTRACTION=1 (production), defer Docling
        # extraction to the arq queue so upload returns 201 immediately with
        # status=uploaded; the portal already polls /documents for status. The
        # hermetic default (ASYNC_EXTRACTION unset) keeps the synchronous path
        # so the existing tests + the M9 gate are unchanged.
        async_extraction = os.environ.get("ASYNC_EXTRACTION", "0") == "1"
        if async_extraction:
            doc, created = reg.ingest(
                filename=file.filename or "upload",
                content=content,
                mime=mime,
                client_id=client_id,
                deal_id=deal_id,
            )
            # Enqueue the extraction job; the arq worker runs
            # `ingestion_extract_document` against the stored blob. Best-effort:
            # if the queue is unavailable, fall back to synchronous extraction
            # so the upload still produces a usable payload.
            try:
                await _enqueue_extraction(doc.ulid, deal_id or doc.deal_id)
            except Exception as exc:  # pragma: no cover - queue optional
                log.warning("async extraction enqueue failed (%s); extracting inline", exc)
                result = extract(content, file.filename or "upload")
                reg.attach_extraction(doc.ulid, result)
                doc = reg.get_document(doc.ulid) or doc
        else:
            result = extract(content, file.filename or "upload")
            classification = classify("\n".join(b.text for b in result.text_blocks[:20]))
            doc, created = reg.ingest(
                filename=file.filename or "upload",
                content=content,
                mime=mime,
                client_id=client_id,
                deal_id=deal_id,
                classification=classification,
                extraction=result,
            )
        return {
            "document_ulid": doc.ulid,
            "deal_id": doc.deal_id,
            "kind": doc.kind,
            "effective_kind": doc.effective_kind,
            "status": doc.lifecycle_status,
            "lifecycle_status": doc.lifecycle_status,
            "classification_confidence": doc.classification_confidence,
            "classification_via": doc.classification_via,
            "created": created,
            "extraction_url": f"/documents/{doc.ulid}/extraction",
        }

    @app.get("/documents/{document_ulid}")
    async def get_document(document_ulid: str) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        doc = reg.get_document(document_ulid)
        if doc is None:
            raise HTTPException(404, "document not found")
        return {
            **serialize_document(doc),
            "sha256": doc.sha256,
            "signed_url": reg.signed_url(document_ulid),
        }

    @app.patch("/documents/{document_ulid}/metadata")
    async def patch_document_metadata(
        document_ulid: str,
        body: dict[str, Any],
        x_actor_id: Annotated[str | None, Header(alias="X-Actor-Id")] = None,
    ) -> dict[str, Any]:
        """DD M6: reviewer inventory-metadata edit (+ optional lifecycle).

        The actor comes from ``X-Actor-Id`` (injected by the portal BFF from
        the authenticated principal), never from the body; edits and
        lifecycle changes are audited with that actor.
        """
        if not x_actor_id or not x_actor_id.strip():
            raise HTTPException(400, "X-Actor-Id header is required")
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        try:
            doc = reg.patch_metadata(document_ulid, body, actor=x_actor_id)
        except KeyError:
            raise HTTPException(404, "document not found") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return serialize_document(doc)

    @app.get("/documents/{deal_id}/readiness")
    async def get_readiness(
        deal_id: str, template: str = "financial_dd", periods: str | None = None
    ) -> dict[str, Any]:
        """DD M6: data-room readiness (coverage, unknowns, missing periods)."""
        from fany_ingestion.readiness import parse_periods

        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        try:
            return dict(
                reg.readiness(deal_id, template=template, periods=parse_periods(periods))
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/documents/{document_ulid}/extraction")
    async def get_extraction(document_ulid: str) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        try:
            payload: dict[str, Any] = reg.extraction_payload(document_ulid)
        except KeyError:
            raise HTTPException(404, "extraction not found") from None
        if not payload.get("markdown"):
            payload = {**payload, "markdown": payload_markdown(payload)}
        return payload

    @app.post("/documents/{document_ulid}/anonymise")
    async def anonymise_document(document_ulid: str) -> Response:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        settings = get_settings()
        try:
            plaintext = reg.decrypted_blob(document_ulid).decode("utf-8", errors="replace")
        except KeyError:
            raise HTTPException(404, "document not found") from None
        # Prefer the extraction text blocks when available (more complete than
        # the raw blob), falling back to the decrypted original.
        extraction_text = plaintext
        try:
            payload = reg.extraction_payload(document_ulid)
            extraction_text = (
                "\n".join(b.get("text", "") for b in payload.get("text_blocks", [])) or plaintext
            )
        except KeyError:
            pass
        result = presidio_anonymise(
            extraction_text,
            presidio_enabled=settings.presidio_enabled,
            presidio_endpoint=settings.presidio_endpoint,
        )
        headers = {"X-Presidio-Skipped": "true"} if result.skipped else {}
        return JSONResponse(
            content={"anonymised": result.anonymised, "findings": result.findings},
            headers=headers,
        )

    @app.post("/documents/{deal_id}/checklist", status_code=201)
    async def set_checklist(deal_id: str, body: dict[str, Any]) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        types = body.get("types", [])
        rows = reg.set_checklist(deal_id, types)
        return {
            "deal_id": deal_id,
            "checklist": [{"kind": r.kind, "status": r.status} for r in rows],
        }

    @app.patch("/documents/{deal_id}/checklist/{kind}")
    async def patch_checklist(deal_id: str, kind: str, body: dict[str, Any]) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        status = body.get("status")
        if status is None:
            raise HTTPException(400, "status required")
        try:
            row = reg.patch_checklist(deal_id, kind, status)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if row is None:
            raise HTTPException(404, "checklist row not found")
        return {"deal_id": deal_id, "kind": row.kind, "status": row.status}

    @app.get("/documents/{deal_id}/coverage")
    async def get_coverage(deal_id: str) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        return dict(reg.coverage(deal_id))

    @app.get("/documents/{deal_id}/request-list")
    async def get_request_list(deal_id: str, language: str = "en") -> dict[str, Any]:
        """AGENTS_31: ranked document request list derived from the coverage map.

        Returns structured items (what, why, which analysis it blocks) plus a
        copyable plain-text block for the advisor email. Derived each call, so
        marking an item received drops it on the next request.
        """
        from fany_ingestion.request_list import build_request_list, request_list_text

        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        coverage = reg.coverage(deal_id)
        items = build_request_list(coverage, language)
        # DD M6 (additive): the same gaps as deterministic OpenItems, plus
        # unknown classifications, from the readiness assessor. ``items`` and
        # ``text`` keep their legacy shape.
        open_items = reg.readiness(deal_id)["open_items"]
        return {
            "deal_id": deal_id,
            "items": items,
            "text": request_list_text(items, language),
            "open_items": open_items,
        }

    @app.post("/documents/{deal_id}/coverage/request", status_code=201)
    async def request_coverage_item(deal_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """AGENTS_30.4: record a not-found Q&A as a requested-not-received item.

        A Q&A that can't be answered from the data room marks the document
        ``kind`` it needs as ``requested`` on the coverage map (created if the
        checklist has no such row), closing the loop the plan specified.
        """
        kind = body.get("kind")
        if not kind:
            raise HTTPException(422, "kind is required")
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        row = reg.patch_checklist(deal_id, str(kind), "requested")
        return {"deal_id": deal_id, "kind": row.kind, "status": row.status}

    @app.post("/deals/{deal_id}/offboard")
    async def offboard_deal(deal_id: str) -> dict[str, Any]:
        """AGENTS_30 deal offboarding: purge documents, retain audit + benchmark.

        Deletes the deal's raw document blobs (right to erasure) and returns a
        manifest confirming the audit trail and anonymised benchmark aggregates
        are retained — the carve-out a DPA negotiation asks about.
        """
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        return dict(reg.offboard_deal(deal_id))

    # ---- year-two data-room placeholders (always 503 in year one) ----------
    @app.get("/data-room/providers")
    async def data_room_providers() -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "providers": [],
                "message": "Data-room connectors available in year two",
                "retry_after": "2027-01-01",
            },
            headers={"Retry-After": "86400"},
        )

    @app.post("/data-room/connect")
    async def data_room_connect() -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "providers": [],
                "message": "Data-room connectors available in year two",
                "retry_after": "2027-01-01",
            },
            headers={"Retry-After": "86400"},
        )

    @app.get("/kinds")
    async def list_kinds() -> dict[str, list[str]]:
        return {"kinds": list(DOCUMENT_KINDS)}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("INGESTION_PORT", "8081")))
