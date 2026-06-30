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
    """Enqueue an ``ingestion.extract_document`` job against the arq queue.

    Best-effort: if the arq client cannot be built (no Redis), the call is a
    no-op and the upload handler falls back to synchronous extraction. Never
    raises — a queueing failure must not break the upload.
    """
    try:
        from arq import ArqRedis
        from fany_config import get_settings

        redis_url = get_settings().redis_url
        if not redis_url:
            return
        # arq's ArqRedis wraps an asyncio connection pool; enqueue_job is a
        # coroutine. The upload handler awaits this (FastAPI async path).
        from redis.asyncio import ConnectionPool as AsyncConnectionPool

        pool = ArqRedis(AsyncConnectionPool.from_url(redis_url))
        await pool.enqueue_job(
            "ingestion.extract_document",
            document_ulid=document_ulid,
            deal_id=deal_id,
        )
    except Exception as exc:
        log.warning("enqueue_extraction failed for %s: %s", document_ulid, exc)


def _redis_settings(url: str) -> Any:  # pragma: no cover - import guard
    from urllib.parse import urlparse

    from arq.connections import RedisSettings

    parsed = urlparse(url)
    return RedisSettings(
        host=parsed.hostname or "redis",
        port=parsed.port or 6379,
        password=parsed.password,
        database=int(parsed.path.lstrip("/") or 0),
    )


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
