"""Linker rerank: Cohere v2 wire via slot, TF-IDF fallback. Hermetic."""

from __future__ import annotations

import json
import os

import httpx
import pytest
from fany_graph.linker.rerank import rerank

AZURE_ROOT = "https://hotepconseil.services.ai.azure.com"
CANDIDATES = [
    {"text": "revenue growth in europe", "id": "a"},
    {"text": "unrelated cooking recipe", "id": "b"},
    {"text": "europe revenue decline", "id": "c"},
]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(("FANY_RERANKING_", "AZURE_OPENAI_", "COHERE_")):
            monkeypatch.delenv(name, raising=False)


def _set_slot(monkeypatch):
    monkeypatch.setenv("FANY_RERANKING_BASE_URL", AZURE_ROOT)
    monkeypatch.setenv("FANY_RERANKING_MODEL", "Cohere-rerank-v5-fast")
    monkeypatch.setenv("FANY_RERANKING_API_KEY", "test-key-not-real")


def test_slot_rerank_wire(monkeypatch):
    _set_slot(monkeypatch)
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["api_key"] = request.headers.get("api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"results": [
            {"index": 2, "relevance_score": 0.91},
            {"index": 0, "relevance_score": 0.42},
        ]})

    out = rerank("europe revenue", CANDIDATES, top_k=2,
                 transport=httpx.MockTransport(handler))
    assert [c["id"] for c in out] == ["c", "a"]
    assert out[0]["rerank_score"] == 0.91
    assert seen["url"] == f"{AZURE_ROOT}/providers/cohere/v2/rerank"
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["api_key"] == "test-key-not-real"
    assert seen["body"]["model"] == "Cohere-rerank-v5-fast"
    assert seen["body"]["query"] == "europe revenue"
    assert seen["body"]["top_n"] == 2
    assert len(seen["body"]["documents"]) == 3


def test_alias_endpoint_base_resolves(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_RERANKING_ENDPOINT",
                       f"{AZURE_ROOT}/providers/cohere/v2/rerank")
    monkeypatch.setenv("AZURE_OPENAI_RERANKING_MODEL", "Cohere-rerank-v5-fast")
    monkeypatch.setenv("AZURE_OPENAI_RERANKING_API_KEY", "alias-key")
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 1.0}]})

    out = rerank("q", CANDIDATES, top_k=1, transport=httpx.MockTransport(handler))
    assert seen["url"] == f"{AZURE_ROOT}/providers/cohere/v2/rerank"
    assert out[0]["id"] == "a"


def test_failure_falls_back_to_tfidf(monkeypatch):
    _set_slot(monkeypatch)
    out = rerank("europe revenue", CANDIDATES, top_k=2,
                 transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    assert len(out) == 2
    assert {c["id"] for c in out} <= {"a", "b", "c"}


def test_unconfigured_uses_tfidf(monkeypatch):
    out = rerank("europe revenue", CANDIDATES, top_k=2)
    assert len(out) == 2
    assert out[0]["id"] in {"a", "c"}


def test_partial_slot_falls_back_not_raises(monkeypatch):
    monkeypatch.setenv("FANY_RERANKING_BASE_URL", AZURE_ROOT)
    out = rerank("europe revenue", CANDIDATES, top_k=1)
    assert len(out) == 1
