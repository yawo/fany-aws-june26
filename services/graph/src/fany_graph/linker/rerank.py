"""Reranking step for the cross-document linker (F5).

When the reranking capability slot is configured
(``FANY_RERANKING_BASE_URL/_MODEL/_API_KEY``; deprecated
``AZURE_OPENAI_RERANKING_ENDPOINT/_MODEL/_API_KEY`` alias still works),
reranks via the Cohere v2 wire — on Azure AI Foundry that is
``{origin}/providers/cohere/v2/rerank`` (model e.g.
``Cohere-rerank-v5-fast``). Legacy ``COHERE_API_KEY`` (direct Cohere
``/v2/rerank``, ``rerank-english-v3.0``) still works when no slot is
set. Unconfigured, partially configured, or any call failure falls
back to a simple TF-IDF cosine similarity reranker (stdlib only), so
reranking never breaks linking.
"""

from __future__ import annotations

import logging
import math
import os
import re
from collections import Counter
from typing import Any

log = logging.getLogger("fany_graph.linker.rerank")

_TOKEN_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def _tfidf_rerank(query: str, candidates: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """TF-IDF cosine similarity reranker (stdlib only)."""
    query_tokens = _tokenize(query)
    if not query_tokens or not candidates:
        return candidates[:top_k]

    # Build document frequency
    doc_tokens = []
    for c in candidates:
        text = c.get("text", "") or c.get("name", "") or ""
        doc_tokens.append(_tokenize(text))

    n_docs = len(candidates)
    df: Counter[str] = Counter()
    for tokens in doc_tokens:
        df.update(set(tokens))

    # IDF
    idf = {t: math.log((n_docs + 1) / (df[t] + 1)) + 1 for t in df}

    # Query TF-IDF vector
    query_tf = Counter(query_tokens)
    query_vec: dict[str, float] = {t: tf * idf.get(t, 1.0) for t, tf in query_tf.items()}

    # Score each candidate
    scored: list[tuple[float, int]] = []
    for i, tokens in enumerate(doc_tokens):
        doc_tf = Counter(tokens)
        doc_vec = {t: tf * idf.get(t, 1.0) for t, tf in doc_tf.items()}
        # Cosine similarity
        dot = sum(
            query_vec.get(t, 0.0) * doc_vec.get(t, 0.0) for t in set(query_vec) | set(doc_vec)
        )
        norm_q = math.sqrt(sum(v * v for v in query_vec.values())) or 1.0
        norm_d = math.sqrt(sum(v * v for v in doc_vec.values())) or 1.0
        scored.append((dot / (norm_q * norm_d), i))

    scored.sort(key=lambda t: t[0], reverse=True)
    return [candidates[i] for _, i in scored[:top_k]]


def _cohere_rerank(
    query: str,
    candidates: list[dict[str, Any]],
    top_k: int,
    *,
    url: str,
    model: str,
    headers: dict[str, str],
    transport: Any = None,
) -> list[dict[str, Any]]:
    """Rerank via the Cohere v2 rerank wire (httpx POST).

    Body ``{model, query, documents, top_n}``; response
    ``results[]`` sorted by relevance with ``index`` +
    ``relevance_score``. Any failure falls back to TF-IDF.
    """
    import httpx

    documents = [c.get("text", "") or c.get("name", "") or "" for c in candidates]
    try:
        with httpx.Client(timeout=30.0, transport=transport) as client:
            resp = client.post(
                url,
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "model": model,
                    "query": query,
                    "documents": documents,
                    "top_n": top_k,
                },
            )
        resp.raise_for_status()
        results = resp.json().get("results", [])
        reranked: list[dict[str, Any]] = []
        for r in results:
            idx = r["index"]
            if 0 <= idx < len(candidates):
                item = dict(candidates[idx])
                score = r.get("relevance_score")
                if isinstance(score, int | float):
                    item["rerank_score"] = float(score)
                reranked.append(item)
        if not reranked:
            raise ValueError("empty rerank results")
        return reranked[:top_k]
    except Exception as exc:
        log.warning("Cohere rerank failed (%s); falling back to TF-IDF", exc)
        return _tfidf_rerank(query, candidates, top_k)


def rerank(
    query: str,
    candidates: list[dict[str, Any]],
    top_k: int = 10,
    *,
    transport: Any = None,
) -> list[dict[str, Any]]:
    """Rerank candidates by relevance to query.

    Slot first (``FANY_RERANKING_*`` / deprecated Azure alias), then
    legacy ``COHERE_API_KEY``, else TF-IDF. Failure at any step falls
    back to TF-IDF rather than raising into the linker.
    """
    if not candidates:
        return []
    top_k = min(top_k, len(candidates))

    from fany_config import slot_from_env
    from fany_config.provider_slots import PartialSlotError

    try:
        slot = slot_from_env("reranking")
    except PartialSlotError as exc:
        log.warning("reranking slot misconfigured (%s); falling back to TF-IDF", exc)
        return _tfidf_rerank(query, candidates, top_k)
    if slot is not None:
        return _cohere_rerank(
            query,
            candidates,
            top_k,
            url=slot.endpoint(),
            model=slot.model,
            headers=slot.headers(),
            transport=transport,
        )
    api_key = os.environ.get("COHERE_API_KEY")
    if api_key:
        return _cohere_rerank(
            query,
            candidates,
            top_k,
            url="https://api.cohere.com/v2/rerank",
            model=os.environ.get("COHERE_RERANK_MODEL", "rerank-english-v3.0"),
            headers={"Authorization": f"Bearer {api_key}"},
            transport=transport,
        )
    return _tfidf_rerank(query, candidates, top_k)
