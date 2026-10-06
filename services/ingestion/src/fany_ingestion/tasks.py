"""arq tasks for the ingestion service (FULL_REVIEW_1 B2).

The Docling extraction of a 50-page annual report takes seconds-to-minutes;
running it inline in the HTTP request blocks the worker and violates the PRD
"24-72h" SLA under concurrent load. These tasks move extraction to the arq
queue so ``POST /documents`` returns 201 immediately with ``status=received``
and the portal's existing ``/documents`` poll surfaces ``status=extracted``
when the job completes.

Hermetic by default: ``enqueue_extraction`` is a no-op when no Redis URL is
configured (the upload handler falls back to synchronous extraction); the
``extract_document`` task is registered on the arq worker (see
``infra/arq_worker.py``) and idempotent (re-running it on an already-extracted
document is a no-op).
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("fany_ingestion.tasks")


async def enqueue_extraction(document_ulid: str, deal_id: str) -> None:
    """Enqueue the worker's ``ingestion_extract_document`` job.

    Raises when the queue is unreachable or unconfigured: the upload handler
    then extracts inline. (This used to swallow every error and enqueue
    ``ingestion.extract_document``, a name no worker registers, so async
    uploads stayed ``received`` forever.)
    """
    from arq import create_pool
    from arq.connections import RedisSettings
    from fany_config import get_settings

    redis_url = get_settings().redis_url
    if not redis_url:
        raise RuntimeError("REDIS_URL is not configured")
    pool = await create_pool(RedisSettings.from_dsn(redis_url))
    try:
        await pool.enqueue_job(
            "ingestion_extract_document", document_ulid=document_ulid, deal_id=deal_id
        )
    finally:
        await pool.aclose()


async def extract_document(ctx: dict[str, Any], *, document_ulid: str, deal_id: str) -> str:
    """arq task: extract a stored document + attach the result (FULL_REVIEW_1 B2).

    Loads the encrypted blob, runs Docling extraction, attaches the result to
    the document row (status transitions received -> extracted), and publishes
    the ``document.extracted`` event. Idempotent: if the document is already
    extracted, the task is a no-op.
    """
    try:
        from fany_ingestion.app import _build_registry
        from fany_ingestion.extractor import extract
    except Exception as exc:  # pragma: no cover - import guard for the arq container
        log.warning("extract_document imports failed: %s", exc)
        return f"error:{exc}"
    try:
        registry = _build_registry()
        doc = registry.get_document(document_ulid)
        if doc is None:
            return "missing"
        if doc.status == "extracted":
            return "already-extracted"
        blob = registry.decrypted_blob(document_ulid)
        result = extract(blob, doc.filename)
        registry.attach_extraction(document_ulid, result)
        return "extracted"
    except Exception as exc:  # pragma: no cover - a job must never crash arq
        log.warning("extract_document failed for %s: %s", document_ulid, exc)
        return f"error:{exc}"


__all__ = ["enqueue_extraction", "extract_document"]
