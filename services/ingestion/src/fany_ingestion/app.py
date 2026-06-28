"""FastAPI application for the ingestion & document management service.

Exposes the AGENTS_01 surface:
    POST /documents                      upload + classify + extract
    GET  /documents/{id}                  metadata + signed URL
    GET  /documents/{id}/extraction      Docling JSON payload
    POST /documents/{id}/anonymise       Presidio (or mock) anonymisation
    POST /documents/{deal_id}/checklist  declare expected types
    PATCH /documents/{deal_id}/checklist/{type}  mark checklist status
    GET  /documents/{deal_id}/coverage   data-room coverage map
    GET  /data-room/providers            year-two placeholder (503)
    POST /data-room/connect              year-two placeholder (503)
    GET  /healthz  GET  /readyz          liveness + readiness
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from fany_config import get_settings
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response

from fany_ingestion.classifier import classify
from fany_ingestion.extractor import extract
from fany_ingestion.models import DOCUMENT_KINDS
from fany_ingestion.presidio import anonymise as presidio_anonymise
from fany_ingestion.registry import DocumentRegistry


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
    except Exception:  # noqa: BLE001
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
    from fany_obs import build_health_app

    base = build_health_app("ingestion", ready_fn=_dependency_ready)
    app = base
    app.state.registry = registry

    @app.get("/documents")
    async def list_documents(deal_id: str | None = None) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        with reg._sessionmaker() as session:  # noqa: SLF001
            from sqlalchemy import select

            from fany_ingestion.models import Document

            stmt = select(Document)
            if deal_id:
                stmt = stmt.where(Document.deal_id == deal_id)
            rows = session.scalars(stmt).all()
            return {
                "documents": [
                    {
                        "ulid": d.ulid,
                        "deal_id": d.deal_id,
                        "filename": d.filename,
                        "kind": d.kind,
                        "status": d.status,
                    }
                    for d in rows
                ]
            }

    @app.post("/documents", status_code=201)
    async def upload_document(
        file: Annotated[UploadFile, File()],
        client_id: Annotated[str, Header(alias="X-Client-Id")],
        deal_id: Annotated[str | None, Header(alias="X-Deal-Id")] = None,
    ) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        content = await file.read()
        result = extract(content, file.filename or "upload")
        classification = classify("\n".join(b.text for b in result.text_blocks[:20]))
        doc, created = reg.ingest(
            filename=file.filename or "upload",
            content=content,
            mime=file.content_type or "application/octet-stream",
            client_id=client_id,
            deal_id=deal_id,
            classification=classification,
            extraction=result,
        )
        return {
            "document_ulid": doc.ulid,
            "deal_id": doc.deal_id,
            "kind": doc.kind,
            "status": doc.status,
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
            "ulid": doc.ulid,
            "deal_id": doc.deal_id,
            "filename": doc.filename,
            "mime": doc.mime,
            "kind": doc.kind,
            "sha256": doc.sha256,
            "status": doc.status,
            "created_at": doc.created_at.isoformat(),
            "signed_url": reg.signed_url(document_ulid),
        }

    @app.get("/documents/{document_ulid}/extraction")
    async def get_extraction(document_ulid: str) -> dict[str, Any]:
        reg = app.state.registry
        if reg is None:
            reg = app.state.registry = _build_registry()
        try:
            payload: dict[str, Any] = reg.extraction_payload(document_ulid)
        except KeyError:
            raise HTTPException(404, "extraction not found") from None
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
