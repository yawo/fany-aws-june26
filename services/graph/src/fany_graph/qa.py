"""Deal Q&A: "Ask the Data Room" (AGENTS_21).

Answer plain-language questions over a deal's documents with a hard rule: **no
citation, no claim**. Two guarantees make this compliance-safe where a public
chatbot is not:

1. **Scope guard.** Retrieval is filtered to the deal's document set *in the
   query*, so a question on deal A is physically unable to surface deal B chunks
   — not a post-filter that can be bypassed.
2. **No citation, no claim.** If retrieval finds nothing above the confidence
   floor, the answer is "not found in the data room" (with the documents that
   might contain it), never a fabricated claim. Every returned sentence carries
   a citation into the AGENTS_20 evidence panel.

The retrieval stack (pgvector + FalkorDB + reranking) already exists; this is a
new consumer of it, not new infrastructure. ``retrieve`` and ``synthesize`` are
injected so the logic is hermetically testable without a live LLM or DB.
"""

from __future__ import annotations

from typing import Any, Protocol

from fany_config import EvidenceSourceRef
from pydantic import BaseModel, Field

MIN_CITATION_CONFIDENCE = 0.3
"""Below this retrieval similarity, treat the corpus as silent (no claim)."""


class RetrievedChunk(BaseModel):
    """One retrieved passage, already scoped to the deal."""

    document_id: str
    deal_id: str
    page: int | None = None
    quote: str | None = None
    similarity: float = 0.0


class QAAnswer(BaseModel):
    """Answer to a deal question (``POST /deals/{deal_id}/qa``)."""

    question: str
    deal_id: str
    answer: str
    citations: list[EvidenceSourceRef] = Field(default_factory=list)
    confidence: float = 0.0
    found: bool = False


class Retriever(Protocol):
    def __call__(self, question: str, deal_id: str) -> list[RetrievedChunk]: ...


class _Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class _VectorStore(Protocol):
    def retrieve(
        self, query: list[float], *, deal_id: str | None = ..., limit: int = ...
    ) -> list[dict[str, Any]]: ...


class VectorStoreRetriever:
    """Real retriever: embed the question, pull deal-scoped chunks, hydrate refs.

    Binds AGENTS_21 to the existing retrieval stack (embedder + pgvector). The
    deal filter is applied *in the vector query* (``retrieve(deal_id=...)``), so
    a question on deal A physically cannot return deal B chunks. Node metadata
    (page/quote/source document) is hydrated via ``get_node``.
    """

    def __init__(self, embedder: _Embedder, vector_store: _VectorStore, get_node: Any) -> None:
        self._embed = embedder
        self._store = vector_store
        self._get_node = get_node

    def __call__(self, question: str, deal_id: str) -> list[RetrievedChunk]:
        query = self._embed.embed([question])[0]
        rows = self._store.retrieve(query, deal_id=deal_id, limit=8)
        chunks: list[RetrievedChunk] = []
        for row in rows:
            node = self._get_node(row.get("node_ulid", "")) or {}
            chunks.append(
                RetrievedChunk(
                    document_id=str(node.get("source_document_ulid") or row.get("node_ulid", "")),
                    # Carry the row's OWN deal_id — never fall back to the queried
                    # deal, or a row missing deal_id would silently pass the
                    # cross-deal backstop in answer_question (defence in depth).
                    deal_id=str(row.get("deal_id") or ""),
                    page=node.get("page"),
                    quote=node.get("quote") or node.get("text"),
                    similarity=float(row.get("similarity", 0.0)),
                )
            )
        return chunks


class Synthesizer(Protocol):
    def __call__(self, question: str, chunks: list[RetrievedChunk]) -> str: ...


QA_SYNTH_PROMPT_VERSION = "qa-synth-v1"
"""Versioned into the audit envelope so a compliance reviewer can tie any
answer back to the exact synthesis prompt that produced it (P1 #10)."""


def _stitch(chunks: list[RetrievedChunk]) -> str:
    return " ".join(c.quote or "" for c in chunks if c.quote)


class LLMSynthesizer:
    """Judgment-category answer synthesis over the retrieved quotes (P1 #10).

    The grounding contract stays intact: the prompt forbids claims beyond the
    supplied quotes (the citations the caller attaches are exactly those
    quotes), and any LLM failure or empty reply degrades to the extractive
    quote-stitch — never a fabricated answer, never a crashed endpoint.
    ``last_model`` reports what actually ran so the audit envelope stays
    honest ("judgment" vs the "extractive-quotes" fallback).
    """

    prompt_version = QA_SYNTH_PROMPT_VERSION

    def __init__(self, chat: Any | None = None) -> None:
        # ``chat(category, messages) -> str`` (fany_llm.chat_complete-shaped);
        # None resolves the real router lazily so tests stay hermetic.
        self._chat = chat
        self.last_model: str | None = None

    def __call__(self, question: str, chunks: list[RetrievedChunk]) -> str:
        quotes = "\n".join(
            f"[{i}] ({c.document_id}"
            + (f" p.{c.page}" if c.page is not None else "")
            + f"): {c.quote}"
            for i, c in enumerate(chunks, start=1)
            if c.quote
        )
        prompt = (
            "You are a due-diligence analyst answering a question over a deal's "
            "data room. Answer ONLY from the numbered source quotes below — do "
            "not add facts, figures, or interpretation beyond them. Cite quotes "
            "as [n]. If the quotes do not answer the question, say so.\n"
            f"Question: {question}\n"
            f"Source quotes:\n{quotes}\n"
        )
        messages = [{"role": "user", "content": prompt}]
        try:
            if self._chat is None:
                from fany_llm import chat_complete

                raw = chat_complete("judgment", messages)
            else:
                raw = self._chat("judgment", messages)
        except Exception:
            self.last_model = "extractive-quotes"
            return _stitch(chunks)
        answer = str(raw).strip()
        if not answer:
            self.last_model = "extractive-quotes"
            return _stitch(chunks)
        self.last_model = "judgment"
        return answer


_NOT_FOUND = (
    "Not found in the data room. Documents that might contain this were not "
    "retrieved with enough confidence; consider requesting: {docs}."
)


def answer_question(
    question: str,
    deal_id: str,
    *,
    retrieve: Retriever,
    synthesize: Synthesizer,
    min_confidence: float = MIN_CITATION_CONFIDENCE,
) -> QAAnswer:
    """Answer ``question`` for ``deal_id`` under the no-citation-no-claim rule."""
    chunks = retrieve(question, deal_id)
    # Defence in depth: even if a retriever misbehaves, drop any chunk that is
    # not this deal's — a cross-deal leak must be impossible, not just unlikely.
    scoped = [c for c in chunks if c.deal_id == deal_id]
    strong = [c for c in scoped if c.similarity >= min_confidence]

    if not strong:
        maybe_docs = ", ".join(sorted({c.document_id for c in scoped})) or "none identified"
        return QAAnswer(
            question=question,
            deal_id=deal_id,
            answer=_NOT_FOUND.format(docs=maybe_docs),
            citations=[],
            confidence=0.0,
            found=False,
        )

    answer_text = synthesize(question, strong)
    citations = [
        EvidenceSourceRef(document_id=c.document_id, page=c.page, quote=c.quote)
        for c in strong
    ]
    return QAAnswer(
        question=question,
        deal_id=deal_id,
        answer=answer_text,
        citations=citations,
        confidence=max(c.similarity for c in strong),
        found=True,
    )


__all__ = [
    "MIN_CITATION_CONFIDENCE",
    "QA_SYNTH_PROMPT_VERSION",
    "LLMSynthesizer",
    "QAAnswer",
    "RetrievedChunk",
    "Retriever",
    "Synthesizer",
    "VectorStoreRetriever",
    "answer_question",
]
