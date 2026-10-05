"""Reranking step for the cross-document linker (F5).

When COHERE_API_KEY is set, uses Cohere's rerank API. Otherwise falls back
to a simple TF-IDF cosine similarity reranker using only stdlib.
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
    query: str, candidates: list[dict[str, Any]], top_k: int, api_key: str
) -> list[dict[str, Any]]:
    """Rerank via Cohere rerank API (httpx POST)."""
    import httpx

    documents = []
    for c in candidates:
        text = c.get("text", "") or c.get("name", "") or ""
        documents.append(text)

    try:
        resp = httpx.post(
            "https://api.cohere.com/v1/rerank",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "rerank-english-v3.0",
                "query": query,
                "documents": documents,
                "top_n": top_k,
            },
            timeout=30.0,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
        # Results come back sorted by relevance with an "index" field
        reranked = [candidates[r["index"]] for r in results if r["index"] < len(candidates)]
        return reranked[:top_k]
    except Exception as exc:
        log.warning("Cohere rerank failed (%s); falling back to TF-IDF", exc)
        return _tfidf_rerank(query, candidates, top_k)


def rerank(query: str, candidates: list[dict[str, Any]], top_k: int = 10) -> list[dict[str, Any]]:
    """Rerank candidates by relevance to query.

    Uses Cohere rerank API when COHERE_API_KEY is set, otherwise falls back
    to a simple TF-IDF cosine similarity reranker (stdlib only, no external deps).
    """
    if not candidates:
        return []
    top_k = min(top_k, len(candidates))

    api_key = os.environ.get("COHERE_API_KEY")
    if api_key:
        return _cohere_rerank(query, candidates, top_k, api_key)
    return _tfidf_rerank(query, candidates, top_k)
