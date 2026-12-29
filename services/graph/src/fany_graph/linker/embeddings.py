"""Embeddings for the cross-document linker (AGENTS_03).

Two paths (AGENTS_03 implementation notes):
  - **BGE3 (local, no external call)** for high-volume embedding. When the
    sentence-transformers BGE3 model is installed it is used; otherwise a
    deterministic feature-hashing embedder stands in so the linker stays
    testable in hermetic/CI environments without a model download.
  - **Cohere embed-v3** via an OpenAI-compatible API for cross-lingual
    embedding when BGE3 confidence is low or ``USE_COHERE_EMBED=1``. The
    Cohere path routes through ``fany_llm.create_embeddings`` (the shared
    embeddings client) so it gets the same cost tracking + base URL/key
    config as every chat call (PRD cross-cutting mandate; round-2 review
    finding NEW-GAP-4).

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

# Local BGE model. FANY_EMBEDDING_MODEL is now the remote embedding
# slot model (e.g. text-embedding-3-large), so the local model moved
# to FANY_LOCAL_EMBEDDING_MODEL; a legacy FANY_EMBEDDING_MODEL value
# is honoured only when it names a known local model.
_LEGACY_LOCAL_MODEL = os.environ.get("FANY_EMBEDDING_MODEL", "")
_FANY_EMBEDDING_MODEL = os.environ.get(
    "FANY_LOCAL_EMBEDDING_MODEL",
    _LEGACY_LOCAL_MODEL
    if _LEGACY_LOCAL_MODEL in {"bge-small-en-v1.5", "bge-m3"}
    else "bge-small-en-v1.5",
)

#: Model -> dimension mapping. BGE-M3 uses 1024-dim; bge-small uses 384.
EMBEDDING_MODELS: dict[str, int] = {
    "bge-small-en-v1.5": 384,
    "bge-m3": 1024,
}

#: Default embedding dimension — derived from model when FANY_EMBED_DIM not set.
DEFAULT_DIM = int(
    os.environ.get("FANY_EMBED_DIM", str(EMBEDDING_MODELS.get(_FANY_EMBEDDING_MODEL, 384)))
)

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
        # FULL_REVIEW_1 C3: sentence-transformers is now a declared dependency,
        # so the container installs it. But loading the BGE3 model downloads
        # weights from Hugging Face Hub, which breaks the hermetic-by-default
        # posture the PRD mandates (CI/dev must not touch the network or depend
        # on a model cache). Gate the actual model load behind
        # ``FANY_BGE3_ENABLED=1`` (set in the production graph container); the
        # hermetic default falls back to :class:`LocalHashEmbedder` immediately.
        if os.environ.get("FANY_BGE3_ENABLED", "0") != "1":
            self._model = None
            self.fallback_used = True
            return self._model
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
            log.info("loaded BGE3 model %s", self.model_name)
        except Exception as exc:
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
        except Exception as exc:
            log.warning("BGE3 encode failed (%s); using local hash fallback", exc)
            self.fallback_used = True
            return self.fallback.embed(texts)


class CohereEmbedder:
    """Cohere embed-v3 via the shared ``fany_llm`` embeddings client.

    Cross-lingual; used when ``USE_COHERE_EMBED=1`` or when the BGE3 path
    reports low confidence. The OpenAI-compatible client is injected so tests
    stay hermetic; production wires it through ``fany_llm.create_embeddings``
    (the ``embeddings`` LLM category) so the Cohere call is logged against
    the same cost tracker + base URL/key config as every chat completion.
    """

    name = "cohere"

    def __init__(
        self,
        client: Any | None = None,
        model: str | None = None,
        dim: int = DEFAULT_DIM,
    ) -> None:
        self._client = client
        # Model precedence: explicit > embedding slot
        # (FANY_EMBEDDING_MODEL / deprecated Azure alias) > legacy
        # COHERE_MODEL > embed-v3. Without this the old default would
        # override the slot model on every create_embeddings call.
        slot_model = ""
        try:
            from fany_config import slot_from_env

            slot = slot_from_env("embedding")
            slot_model = slot.model if slot is not None else ""
        except Exception:
            slot_model = ""
        self._model = model or slot_model or os.environ.get("COHERE_MODEL", "embed-v3")
        self.dim = dim

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        # Route through fany_llm so the Cohere embeddings call gets the same
        # observability (cost tracking, base URL/key config via the
        # `embeddings` LLM category) as every chat call. No direct
        # openai.OpenAI instantiation lives outside packages/fany-llm
        # (PRD cross-cutting mandate; round-2 review finding NEW-GAP-4).
        from fany_llm import create_embeddings

        class _RoutedClient:
            """Adapter exposing the embeddings.create surface the embedder
            calls, backed by fany_llm.create_embeddings."""

            def __init__(self, model: str) -> None:
                self._model = model
                self.embeddings = self

            def create(self, *, model: str, input: list[str]) -> Any:
                return _EmbeddingsResponse(create_embeddings(input, model=model or self._model))

        class _EmbeddingsResponse:
            def __init__(self, vectors: list[list[float]]) -> None:
                self.data = [_EmbeddingData(vec) for vec in vectors]

        class _EmbeddingData:
            def __init__(self, vector: list[float]) -> None:
                self.embedding = vector

        self._client = _RoutedClient(str(self._model))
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
    bge3_model: str | None = None,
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
    model = bge3_model or f"BAAI/{_FANY_EMBEDDING_MODEL}"
    return BGE3Embedder(model_name=model, dim=dim)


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
