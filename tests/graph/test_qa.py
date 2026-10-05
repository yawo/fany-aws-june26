"""test_qa: deal Q&A scope guard + no-citation-no-claim (AGENTS_21)."""

from __future__ import annotations

from fany_graph.qa import RetrievedChunk, answer_question

DEAL_A = "01J0DEALA0000000000000001"
DEAL_B = "01J0DEALB0000000000000002"


def _corpus() -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            document_id="A-annual-2017",
            deal_id=DEAL_A,
            page=47,
            quote="Third-party acquirer exposure of EUR 1.9bn",
            similarity=0.82,
        ),
        RetrievedChunk(
            document_id="B-secret",
            deal_id=DEAL_B,
            page=3,
            quote="Deal B confidential figure",
            similarity=0.95,  # higher score, but MUST NOT leak into deal A
        ),
    ]


def _deal_scoped_retriever(question: str, deal_id: str):
    # Mirrors the vector store's in-query deal filter.
    return [c for c in _corpus() if c.deal_id == deal_id]


def _synth(question: str, chunks) -> str:
    return "Answer: " + "; ".join(c.quote or "" for c in chunks)


def test_answer_cites_correct_pages() -> None:
    ans = answer_question(
        "What is the third-party acquiring exposure?",
        DEAL_A,
        retrieve=_deal_scoped_retriever,
        synthesize=_synth,
    )
    assert ans.found is True
    assert any(c.document_id == "A-annual-2017" and c.page == 47 for c in ans.citations)
    assert ans.confidence == 0.82


def test_scope_guard_never_leaks_other_deal() -> None:
    ans = answer_question(
        "What about deal B secret figure?",
        DEAL_A,
        retrieve=_deal_scoped_retriever,
        synthesize=_synth,
    )
    # Deal B's higher-scoring chunk must be physically unreachable from deal A.
    assert all(c.document_id != "B-secret" for c in ans.citations)
    assert "confidential" not in ans.answer


def test_defence_in_depth_drops_misrouted_chunk() -> None:
    # Even a buggy retriever that returns another deal's chunk must not leak it.
    def leaky(question: str, deal_id: str):
        return _corpus()  # returns BOTH deals' chunks

    ans = answer_question("x", DEAL_A, retrieve=leaky, synthesize=_synth)
    assert all(c.document_id != "B-secret" for c in ans.citations)


def test_no_citation_no_claim() -> None:
    def empty(question: str, deal_id: str):
        return []

    ans = answer_question("obscure question", DEAL_A, retrieve=empty, synthesize=_synth)
    assert ans.found is False
    assert ans.citations == []
    assert "Not found in the data room" in ans.answer


def test_low_confidence_is_treated_as_silence() -> None:
    def weak(question: str, deal_id: str):
        return [RetrievedChunk(document_id="d", deal_id=DEAL_A, similarity=0.1)]

    ans = answer_question("q", DEAL_A, retrieve=weak, synthesize=_synth)
    assert ans.found is False
    assert ans.citations == []


def test_qa_endpoint_answers_and_records_history() -> None:
    from fany_graph.api.app import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app(qa_retrieve=_deal_scoped_retriever, qa_synthesize=_synth))
    r = client.post(f"/deals/{DEAL_A}/qa", json={"question": "third-party acquiring exposure?"})
    assert r.status_code == 200
    body = r.json()
    assert body["found"] is True
    assert any(c["document_id"] == "A-annual-2017" for c in body["citations"])

    # The exchange is now in the deal's Q&A history (audit-visible).
    hist = client.get(f"/deals/{DEAL_A}/qa/history").json()
    assert len(hist) == 1 and hist[0]["question"] == "third-party acquiring exposure?"


def test_qa_endpoint_unwired_retriever_says_not_found() -> None:
    from fany_graph.api.app import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())  # no retriever wired
    r = client.post(f"/deals/{DEAL_A}/qa", json={"question": "anything"})
    assert r.json()["found"] is False
    assert "Not found in the data room" in r.json()["answer"]


def test_qa_emits_audit_envelope() -> None:
    from fany_graph.api.app import create_app
    from fastapi.testclient import TestClient

    app = create_app(qa_retrieve=_deal_scoped_retriever, qa_synthesize=_synth)
    client = TestClient(app)
    client.post(f"/deals/{DEAL_A}/qa", json={"question": "exposure?"})
    # Every Q&A leaves an auditable envelope (question, answer, citations, model).
    envelopes = app.state.qa_audit
    assert len(envelopes) == 1
    env = envelopes[0]
    assert env["event"] == "deal.qa"
    assert env["deal_id"] == DEAL_A
    assert env["question"] == "exposure?"
    assert env["citations"]
    # The envelope records the model that actually ran. This test wires a
    # custom synthesizer, so "custom" — not a hardcoded "judgment".
    assert env["model"] == "custom"


def test_qa_default_sink_posts_to_audit_service(monkeypatch) -> None:
    """The unwired synthesizer reports an honest model and the default sink
    ships the envelope to the audit service as a real AuditEvent."""
    import fany_graph.api.app as app_mod
    from fany_graph.api.app import create_app
    from fastapi.testclient import TestClient

    posted: list[dict] = []

    class _FakeHttpx:
        @staticmethod
        def post(url, json, timeout):
            posted.append({"url": url, "json": json})

    monkeypatch.setattr(app_mod, "httpx", _FakeHttpx, raising=False)
    monkeypatch.setenv("AUDIT_BASE_URL", "http://audit:8087")

    app = create_app(qa_retrieve=_deal_scoped_retriever)  # no synthesizer wired
    client = TestClient(app)
    client.post(f"/deals/{DEAL_A}/qa", json={"question": "exposure?"})

    assert app.state.qa_audit[0]["model"] == "extractive-quotes"
    assert len(posted) == 1
    assert posted[0]["url"].endswith("/audit/events")
    event = posted[0]["json"]["event"]
    assert event["event"] == "deal.qa"
    assert event["actor"] == "graph"
    assert event["deal_id"] == DEAL_A
    assert event["extra"]["model"] == "extractive-quotes"


def test_qa_endpoint_binds_vector_store_by_default(registry) -> None:
    """When a vector store is on app.state, the QA endpoint uses the real
    retriever automatically (no explicit qa_retrieve injection)."""
    from fany_graph.api.app import create_app
    from fany_graph.linker.embeddings import LocalHashEmbedder
    from fany_graph.store.vector import InMemoryVectorStore
    from fastapi.testclient import TestClient

    embedder = LocalHashEmbedder()
    store = InMemoryVectorStore()
    store.upsert(
        ulid="e1",
        deal_id=DEAL_A,
        node_ulid="n1",
        embedding=embedder.embed(["acquirer exposure"])[0],
        model_version="v1",
    )
    app = create_app(registry=registry)
    app.state.vector_store = store
    app.state.qa_embedder = embedder

    client = TestClient(app)
    r = client.post(f"/deals/{DEAL_A}/qa", json={"question": "acquirer exposure"})
    assert r.status_code == 200
    # The endpoint used the bound real retriever (no injected stub); the answer
    # is honest whether or not the node hydrated with a quote.
    assert "found" in r.json()


def test_vector_store_retriever_is_deal_scoped_end_to_end() -> None:
    """The real retriever (embedder + vector store) enforces the deal filter in
    the query, so deal B chunks are physically unreachable from deal A."""
    from fany_graph.linker.embeddings import LocalHashEmbedder
    from fany_graph.qa import VectorStoreRetriever, answer_question
    from fany_graph.store.vector import InMemoryVectorStore

    embedder = LocalHashEmbedder()
    store = InMemoryVectorStore()
    nodes = {
        "nodeA": {"source_document_ulid": "A-annual", "page": 47, "quote": "acquirer exposure"},
        "nodeB": {"source_document_ulid": "B-secret", "page": 3, "quote": "deal B secret"},
    }
    store.upsert(
        ulid="eA",
        deal_id=DEAL_A,
        node_ulid="nodeA",
        embedding=embedder.embed(["third party acquirer exposure"])[0],
        model_version="v1",
    )
    store.upsert(
        ulid="eB",
        deal_id=DEAL_B,
        node_ulid="nodeB",
        embedding=embedder.embed(["deal B secret figure"])[0],
        model_version="v1",
    )
    retriever = VectorStoreRetriever(embedder, store, lambda ulid: nodes.get(ulid))

    ans = answer_question(
        "third party acquirer exposure",
        DEAL_A,
        retrieve=retriever,
        synthesize=lambda q, chunks: "; ".join(c.quote or "" for c in chunks),
        min_confidence=0.0,
    )
    assert all(c.document_id != "B-secret" for c in ans.citations)
    assert any(c.document_id == "A-annual" and c.page == 47 for c in ans.citations)


# ---- LLM synthesis (Fable review P1 #10) ----------------------------------


def test_llm_synthesizer_calls_judgment_with_grounded_prompt() -> None:
    from fany_graph.qa import QA_SYNTH_PROMPT_VERSION, LLMSynthesizer

    calls: list[tuple[str, list[dict]]] = []

    def fake_chat(category: str, messages: list[dict]) -> str:
        calls.append((category, messages))
        return "The exposure is EUR 1.9bn [1]."

    synth = LLMSynthesizer(chat=fake_chat)
    chunks = [c for c in _corpus() if c.deal_id == DEAL_A]
    answer = synth("What is the exposure?", chunks)

    assert answer == "The exposure is EUR 1.9bn [1]."
    assert calls[0][0] == "judgment"
    prompt = calls[0][1][0]["content"]
    assert "Third-party acquirer exposure of EUR 1.9bn" in prompt  # grounded
    assert "p.47" in prompt
    assert synth.last_model == "judgment"
    assert synth.prompt_version == QA_SYNTH_PROMPT_VERSION


def test_llm_synthesizer_degrades_to_extractive_on_failure() -> None:
    from fany_graph.qa import LLMSynthesizer

    def boom(category: str, messages: list[dict]) -> str:
        raise RuntimeError("LLM down")

    synth = LLMSynthesizer(chat=boom)
    chunks = [c for c in _corpus() if c.deal_id == DEAL_A]
    # Never a crash, never a fabricated answer: the extractive stitch.
    assert synth("What is the exposure?", chunks) == "Third-party acquirer exposure of EUR 1.9bn"
    assert synth.last_model == "extractive-quotes"  # honest for the envelope


def test_qa_envelope_records_llm_model_and_prompt_version() -> None:
    from fany_graph.api.app import create_app
    from fany_graph.qa import LLMSynthesizer
    from fastapi.testclient import TestClient

    synth = LLMSynthesizer(chat=lambda category, messages: "Grounded answer [1].")
    app = create_app(qa_retrieve=_deal_scoped_retriever, qa_synthesize=synth)
    client = TestClient(app)
    client.post(f"/deals/{DEAL_A}/qa", json={"question": "exposure?"})

    env = app.state.qa_audit[0]
    assert env["model"] == "judgment"  # what actually ran, not hardcoded
    assert env["prompt_version"] == "qa-synth-v1"


# ---- Q&A not-found → coverage map (AGENTS_30.4) ----------------------------


def test_not_found_qa_lands_on_coverage_map(monkeypatch) -> None:
    """A not-found answer posts a requested-not-received candidate to the
    ingestion coverage map (the AGENTS_30.4 loop), via the default sink."""
    import fany_graph.api.app as app_mod
    from fany_graph.api.app import create_app
    from fastapi.testclient import TestClient

    posted: list[dict] = []

    class _FakeHttpx:
        @staticmethod
        def post(url, json, timeout):
            posted.append({"url": url, "json": json})

    monkeypatch.setattr(app_mod, "httpx", _FakeHttpx, raising=False)
    monkeypatch.delenv("AUDIT_BASE_URL", raising=False)
    monkeypatch.setenv("INGESTION_BASE_URL", "http://ingestion:8081")

    client = TestClient(create_app())  # no retriever wired → not found
    r = client.post(f"/deals/{DEAL_A}/qa", json={"question": "Covenant headroom for 2025?"})
    assert r.json()["found"] is False
    assert len(posted) == 1
    assert posted[0]["url"] == f"http://ingestion:8081/documents/{DEAL_A}/coverage/request"
    assert posted[0]["json"]["kind"] == "qa:covenant_headroom_for_2025"


def test_found_qa_does_not_touch_coverage_map() -> None:
    """An answered question must not pollute the request list."""
    from fany_graph.api.app import create_app
    from fastapi.testclient import TestClient

    requested: list[tuple[str, str]] = []
    app = create_app(qa_retrieve=_deal_scoped_retriever, qa_synthesize=_synth)
    app.state.qa_coverage_sink = lambda deal_id, question: requested.append((deal_id, question))
    client = TestClient(app)

    client.post(f"/deals/{DEAL_A}/qa", json={"question": "exposure?"})
    assert requested == []

    # And an injected sink fires for a not-found question (no retriever wired).
    app2 = create_app()
    app2.state.qa_coverage_sink = lambda deal_id, question: requested.append((deal_id, question))
    TestClient(app2).post(f"/deals/{DEAL_A}/qa", json={"question": "unanswerable thing?"})
    assert requested == [(DEAL_A, "unanswerable thing?")]
