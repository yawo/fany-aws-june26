"""Embeddings for the cross-document linker (AGENTS_03).

Two paths (AGENTS_03 implementation notes):
  - **BGE3 (local, no external call)** for high-volume embedding. When the
    sentence-transformers BGE3 model is installed it is used; otherwise a
    deterministic feature-hashing embedder stands in so the linker stays
    testable in hermetic/CI environments without a model download.
  - **Cohere embed-v3** via an OpenAI-compatible API for cross-lingual
    embedding when BGE3 confidence is low or ``USE_COHERE_EMBED=1``.

Both paths return vectors of the same dimension (default 384, matching
``BAAI/bge-small-en-v1.5``) so the retrieve/classify nodes can mix them.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
from typing import Any, Protocol, runtime_checkable

log = logging.getLogger("fany_graph.linker.embeddings")

#: Default embedding dimension (matches BGE3 small; configurable via env).
DEFAULT_DIM = int(os.environ.get("FANY_EMBED_DIM", "384"))

#: Token pattern for the local hashing embedder: alnum runs of length >= 2.
_TOKEN_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)


@runtime_checkable
class Embedder(Protocol):
    """Minimal embedder contract used by the linker."""

    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def _hash_token(token: str, dim: int) -> tuple[int, float]:
    """Map a token to (bucket, sign) via MD5. Deterministic across processes."""
    digest = hashlib.md5(token.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") % dim
    sign = 1.0 if digest[4] & 1 else -1.0
    return bucket, sign


def _normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


class LocalHashEmbedder:
    """Deterministic feature-hashing embedder (BGE3 local fallback).

    Same text -> same vector; texts sharing tokens have non-zero cosine
    similarity. This is the hermetic stand-in for BGE3 when the model is not
    installed locally, so the linker runs end-to-end without an external call
    or model download (AGENTS_03: "BGE3 local, no external call").
    """

    name = "bge3-local"

    def __init__(self, dim: int = DEFAULT_DIM) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in _tokenize(text):
                bucket, sign = _hash_token(token, self.dim)
                vec[bucket] += sign
            out.append(_normalise(vec))
        return out


class BGE3Embedder:
    """BGE3 local embedder via sentence-transformers.

    Loads the model lazily on first ``embed`` call. When sentence-transformers
    or the model is unavailable, falls back to :class:`LocalHashEmbedder` so the
    linker never hard-fails in dev/CI. The ``fallback_used`` flag lets callers
    decide whether to escalate low-confidence matches to the Cohere path.
    """

    name = "bge3"

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        dim: int = DEFAULT_DIM,
        fallback: Embedder | None = None,
    ) -> None:
        self.model_name = model_name
        self.dim = dim
        self.fallback = fallback or LocalHashEmbedder(dim=dim)
        self._model: Any = None
        self._loaded = False
        self.fallback_used = False

    def _ensure_model(self) -> Any | None:
        if self._loaded:
            return self._model
        self._loaded = True
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

            self._model = SentenceTransformer(self.model_name)
            log.info("loaded BGE3 model %s", self.model_name)
        except Exception as exc:  # noqa: BLE001 - degrade to fallback
            log.warning(
                "BGE3 model %s unavailable (%s); using local hash fallback", self.model_name, exc
            )
            self._model = None
            self.fallback_used = True
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._ensure_model()
        if model is None:
            return self.fallback.embed(texts)
        try:
            import numpy as np

            mat = model.encode(texts, normalize_embeddings=True)
            arr = np.asarray(mat, dtype=float)
            if arr.ndim == 1:
                arr = arr.reshape(1, -1)
            self.dim = int(arr.shape[1])
            return [row.tolist() for row in arr]
        except Exception as exc:  # noqa: BLE001 - degrade to fallback
            log.warning("BGE3 encode failed (%s); using local hash fallback", exc)
            self.fallback_used = True
            return self.fallback.embed(texts)


class CohereEmbedder:
    """Cohere embed-v3 via an OpenAI-compatible API.

    Cross-lingual; used when ``USE_COHERE_EMBED=1`` or when the BGE3 path
    reports low confidence. The OpenAI-compatible client is injected so tests
    stay hermetic; production wires it from ``COHERE_BASE_URL`` /
    ``COHERE_API_KEY`` env (or ``fany_llm`` when configured).
    """

    name = "cohere"

    def __init__(
        self,
        client: Any | None = None,
        model: str | None = None,
        dim: int = DEFAULT_DIM,
    ) -> None:
        self._client = client
        self._model = model or os.environ.get("COHERE_MODEL", "embed-v3")
        self.dim = dim

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        from openai import OpenAI

        base_url = os.environ.get("COHERE_BASE_URL", "https://api.cohere.ai/v1")
        api_key = os.environ.get("COHERE_API_KEY", "")
        self._client = OpenAI(base_url=base_url, api_key=api_key)
        return self._client

    def embed(self, texts: list[str]) -> list[list[float]]:
        client = self._ensure_client()
        response = client.embeddings.create(model=self._model, input=list(texts))
        vectors = [list(map(float, item.embedding)) for item in response.data]
        if vectors:
            self.dim = len(vectors[0])
        return vectors


def build_embedder(
    *,
    use_cohere: bool | None = None,
    cohere_client: Any | None = None,
    bge3_model: str = "BAAI/bge-small-en-v1.5",
    dim: int = DEFAULT_DIM,
) -> Embedder:
    """Factory used by the linker.

    ``use_cohere`` defaults to ``USE_COHERE_EMBED`` env. When true, returns a
    :class:`CohereEmbedder` (with the injected client for tests); otherwise a
    :class:`BGE3Embedder` that degrades to the local hash fallback.
    """
    if use_cohere is None:
        use_cohere = os.environ.get("USE_COHERE_EMBED", "0") == "1"
    if use_cohere:
        return CohereEmbedder(client=cohere_client, dim=dim)
    return BGE3Embedder(model_name=bge3_model, dim=dim)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity for two equal-length vectors (pure-python)."""
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    dot = sum(a[i] * b[i] for i in range(n))
    na = math.sqrt(sum(x * x for x in a[:n]))
    nb = math.sqrt(sum(x * x for x in b[:n]))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
