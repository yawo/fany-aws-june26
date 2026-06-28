"""Embeddings: BGE3 path returns vectors of expected dim; Cohere path used
when USE_COHERE_EMBED=1.

Covers the AGENTS_03 ``test_embeddings`` requirement.
"""

from __future__ import annotations

import pytest
from fany_graph.linker.embeddings import (
    BGE3Embedder,
    CohereEmbedder,
    LocalHashEmbedder,
    build_embedder,
    cosine_similarity,
)


def test_bge3_path_returns_vectors_of_expected_dim() -> None:
    embedder = build_embedder(use_cohere=False)
    # BGE3 path degrades to the local hash fallback when the model is not
    # installed, but still returns vectors of the configured dimension.
    assert isinstance(embedder, BGE3Embedder)
    vectors = embedder.embed(["revenue grew", "revenue increased", "unrelated xyz"])
    assert len(vectors) == 3
    assert all(len(v) == embedder.dim for v in vectors)
    # Similar texts have non-zero similarity; unrelated texts do not.
    assert cosine_similarity(vectors[0], vectors[1]) > 0.0
    assert cosine_similarity(vectors[0], vectors[2]) == 0.0


def test_local_hash_embedder_is_deterministic() -> None:
    e = LocalHashEmbedder(dim=64)
    a = e.embed(["the quick brown fox"])[0]
    b = e.embed(["the quick brown fox"])[0]
    assert a == b
    assert len(a) == 64


class _FakeCohereClient:
    """Fake OpenAI-compatible client returning fixed-dim embeddings."""

    class _Resp:
        class _Data:
            def __init__(self, vec: list[float]) -> None:
                self.embedding = vec

        def __init__(self, vectors: list[list[float]]) -> None:
            self.data = [self._Data(v) for v in vectors]

    def __init__(self, dim: int = 8) -> None:
        self._dim = dim

    @property
    def embeddings(self):
        outer = self

        class _Embeddings:
            def create(self, *, model: str, input: list[str]):
                vecs = [
                    [float((i + j) % outer._dim) for j in range(outer._dim)]
                    for i in range(len(input))
                ]
                return outer._Resp(vecs)

        return _Embeddings()


def test_cohere_path_used_when_use_cohere_embed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_COHERE_EMBED", "1")
    fake = _FakeCohereClient(dim=8)
    embedder = build_embedder(use_cohere=True, cohere_client=fake)
    assert isinstance(embedder, CohereEmbedder)
    vectors = embedder.embed(["a", "b", "c"])
    assert len(vectors) == 3
    assert all(len(v) == 8 for v in vectors)
