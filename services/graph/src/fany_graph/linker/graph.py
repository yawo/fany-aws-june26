"""LangGraph cross-document linker (AGENTS_03).

A LangGraph state machine with five nodes:
    extract_candidates -> embed -> retrieve_candidates
        -> classify_relation -> write_edges -> enrich_line_items

State is persisted per deal via the LangGraph checkpointer so a killed run
resumes from the last checkpoint without re-writing existing nodes/edges.
The compiled graph is invoked once per deal by the extraction run pipeline
(:mod:`fany_graph.run`).
"""

from __future__ import annotations

import logging
import os
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from fany_graph.extraction.models import LINKER_RELATIONS
from fany_graph.linker.embeddings import (
    Embedder,
    build_embedder,
    cosine_similarity,
)
from fany_graph.linker.enrichment import enrich_line_items
from fany_graph.linker.judgment import (
    keyword_verdict,
    llm_verdict,
)
from fany_graph.linker.rerank import rerank
from fany_graph.linker.state import (
    CandidateEdge,
    ClassifiedEdge,
    LinkerState,
    parse_relation,
)
from fany_graph.registry import GraphRegistry
from fany_graph.store.vector import (
    InMemoryVectorStore,
    VectorStore,
    build_vector_store,
)

log = logging.getLogger("fany_graph.linker")

#: Min cosine similarity for a candidate pair to be classified.
# FULL_REVIEW_1 C3: tuneable via ``FANY_SIM_THRESHOLD``. The hermetic
#: default (0.05) is calibrated for the :class:`LocalHashEmbedder` fallback
#: used in CI/dev (unrelated texts share no tokens -> 0.0 similarity, so
#: 0.05 is a safe floor). With real BGE3 vectors (``FANY_BGE3_ENABLED=1`` in
#: production), set ``FANY_SIM_THRESHOLD=0.35`` — BGE3 dense vectors have a
#: non-zero baseline similarity, so the meaningful retrieval floor is higher.
SIM_THRESHOLD = float(os.environ.get("FANY_SIM_THRESHOLD", "0.05"))

#: FULL_REVIEW_1 C1: the linker now persists + retrieves embeddings from a
#: shared VectorStore (pgvector in production, in-memory in dev) so retrieval
#: is not a per-run O(deal_docs^2) dict. The store accumulates across deals
#: (the adjustment-dataset moat, PRD Moat 1). The in-memory backend is the
#: hermetic default; set FANY_VECTOR_STORE_DSN (or the shared POSTGRES_DSN)
#: + FANY_USE_VECTOR_STORE=1 to use the pgvector backend against live infra.
# ponytail: flipped to opt-out — vector store ON by default (set =0 to disable)
FANY_USE_VECTOR_STORE = os.environ.get("FANY_USE_VECTOR_STORE", "1") != "0"

#: Max candidate pairs classified per run (keeps LLM cost bounded).
MAX_CANDIDATES = 100


def _node_label(node: dict[str, Any]) -> str:
    return str(node.get("label") or "")


def _node_text(node: dict[str, Any]) -> str:
    """Best-effort text for embedding + classification.

    Prefers the canonical IFRS name (e.g. "Revenue") plus the reported label
    so a footnote mentioning "Revenue" matches the line item even when the
    reported label is a localised term ("Chiffre d'affaires"). For non-line
    items, the name + extra text form the body.
    """
    extra = node.get("extra") or {}
    parts: list[str] = []
    canonical = node.get("canonical_ifrs")
    if canonical:
        parts.append(str(canonical))
    reported = node.get("reported_label")
    if reported:
        parts.append(str(reported))
    name = node.get("name")
    if name and str(name) not in parts:
        parts.append(str(name))
    if extra.get("text"):
        parts.append(str(extra["text"]))
    return " ".join(p for p in parts if p).strip()


class LinkerGraph:
    """Builds + compiles the LangGraph linker state machine.

    Dependencies (registry, embedder, judgment_fn) are injected so tests stay
    hermetic. The compiled graph accepts a :class:`LinkerState` and returns the
    final state with ``written`` edges + ``progress`` counts.
    """

    def __init__(
        self,
        registry: GraphRegistry,
        *,
        embedder: Embedder | None = None,
        judgment_fn: Any | None = None,
        use_cohere: bool | None = None,
        sim_threshold: float = SIM_THRESHOLD,
        max_candidates: int = MAX_CANDIDATES,
        checkpointer: Any | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        self.registry = registry
        self.embedder = embedder or build_embedder(use_cohere=use_cohere)
        self.judgment_fn = judgment_fn
        self.sim_threshold = sim_threshold
        self.max_candidates = max_candidates
        self.checkpointer = checkpointer if checkpointer is not None else MemorySaver()
        # FULL_REVIEW_1 C1: shared vector store for cross-deal retrieval. When a
        # store is not injected, the linker constructs one lazily from env so
        # the API path (which does not pass vector_store) still persists; tests
        # inject an InMemoryVectorStore to stay hermetic.
        self.vector_store = vector_store if vector_store is not None else _default_vector_store()
        self._app = self._build()

    # ----------------------------------------------------------- node fns
    def _extract_candidates(self, state: LinkerState) -> LinkerState:
        """Collect all extracted entity nodes for the deal's documents.

        Each document's :class:`ExtractionOutput` is stored on the run tracker;
        here we read the candidate node payloads (already written as graph
        nodes by the run pipeline) and keep them in state for embedding.
        """
        candidates = state.get("candidates", [])
        if candidates:
            return {"candidates": candidates}
        deal_id = state.get("deal_id", "")
        result = self.registry.query(deal_id=deal_id, depth=2, limit=500)
        nodes = result.get("nodes", [])
        candidate_labels = {
            "LineItem",
            "Footnote",
            "Disclosure",
            "ManagementStatement",
            "ExternalSignal",
        }
        candidates = [n for n in nodes if _node_label(n) in candidate_labels]
        progress = dict(state.get("progress", {}))
        progress["candidates"] = len(candidates)
        return {"candidates": candidates, "progress": progress}

    def _embed(self, state: LinkerState) -> LinkerState:
        """Embed each candidate's text with the configured embedder.

        FULL_REVIEW_1 C1: the embeddings are also upserted into the shared
        :class:`VectorStore` so a later run (or a cross-deal query) can retrieve
        them without re-embedding. The in-run ``embeddings`` dict is still
        populated so ``_retrieve_candidates`` keeps its existing contract; the
        store write is best-effort (a store failure must not kill the run).
        """
        candidates: list[dict[str, Any]] = state.get("candidates", [])
        texts = [_node_text(n) for n in candidates]
        vectors = self.embedder.embed(texts) if texts else []
        embeddings = {str(n.get("ulid", "")): v for n, v in zip(candidates, vectors, strict=True)}
        deal_id = state.get("deal_id", "")
        model_version = getattr(self.embedder, "name", "fany-embed")
        for node, vec in zip(candidates, vectors, strict=True):
            node_ulid = str(node.get("ulid", ""))
            if not node_ulid:
                continue
            try:
                self.vector_store.upsert(
                    ulid=node_ulid,
                    deal_id=deal_id,
                    node_ulid=node_ulid,
                    embedding=list(vec),
                    model_version=model_version,
                )
            except Exception as exc:  # pragma: no cover - store must not kill the run
                log.warning("vector_store.upsert failed for %s: %s", node_ulid, exc)
        progress = dict(state.get("progress", {}))
        progress["embedded"] = len(embeddings)
        return {"embeddings": embeddings, "candidates": candidates, "progress": progress}

    def _retrieve_candidates(self, state: LinkerState) -> LinkerState:
        """Pair candidates whose cosine similarity exceeds the threshold.

        Each LineItem is paired with every non-LineItem candidate (Footnote,
        Disclosure, ManagementStatement, ExternalSignal) whose text is similar
        enough to plausibly reference it. Pairs are capped at
        :attr:`max_candidates` to bound LLM cost.

        FULL_REVIEW_1 C1: when the shared :class:`VectorStore` holds embeddings
        for this deal (or cross-deal, for the moat path), the in-store retrieve
        is used so retrieval is not O(deal_docs^2) in memory. The in-run
        ``embeddings`` dict is the hermetic fallback when the store has no rows
        (unit tests), so the existing contract is unchanged.
        """
        embeddings: dict[str, list[float]] = state.get("embeddings", {})
        candidates: list[dict[str, Any]] = state.get("candidates", [])
        deal_id = state.get("deal_id", "")
        node_by_ulid = {str(n.get("ulid", "")): n for n in candidates}
        retrieved: list[dict[str, Any]] = []
        for src in candidates:
            if _node_label(src) != "LineItem":
                continue
            src_ulid = str(src.get("ulid", ""))
            src_vec = embeddings.get(src_ulid, [])
            neighbours = self._neighbours(src_ulid, src_vec, deal_id, node_by_ulid, embeddings)
            for dst, sim in neighbours:
                if dst is src:
                    continue
                if _node_label(dst) == "LineItem":
                    continue
                if sim < self.sim_threshold:
                    continue
                retrieved.append(
                    {
                        "from": src,
                        "to": dst,
                        "similarity": float(sim),
                        "reason": "cosine_similarity",
                    }
                )
                if len(retrieved) >= self.max_candidates:
                    break
            if len(retrieved) >= self.max_candidates:
                break
        # F5: rerank retrieved candidates for better precision
        if retrieved:
            query_text = " ".join(_node_text(pair["from"]) for pair in retrieved[:5])
            for pair in retrieved:
                pair["text"] = _node_text(pair["to"])
            retrieved = rerank(query_text, retrieved, top_k=self.max_candidates)
        progress = dict(state.get("progress", {}))
        progress["retrieved"] = len(retrieved)
        return {"retrieved": retrieved, "progress": progress}

    def _neighbours(
        self,
        src_ulid: str,
        src_vec: list[float],
        deal_id: str,
        node_by_ulid: dict[str, dict[str, Any]],
        embeddings: dict[str, list[float]],
    ) -> list[tuple[dict[str, Any], float]]:
        """Return (dst_node, similarity) pairs for a source LineItem.

        FULL_REVIEW_1 C1: queries the shared :class:`VectorStore` (filtered by
        ``deal_id`` for the in-deal pass) and maps each hit back to the in-run
        candidate node. Falls back to the in-run cosine loop when the store
        has no rows for this deal (the hermetic unit-test path), so the existing
        fixture contract is unchanged.
        """
        pairs: list[tuple[dict[str, Any], float]] = []
        seen: set[str] = set()
        if src_vec:
            try:
                hits = self.vector_store.retrieve(
                    src_vec, deal_id=deal_id or None, limit=self.max_candidates
                )
            except Exception as exc:  # pragma: no cover - store must not kill the run
                log.warning("vector_store.retrieve failed for %s: %s", src_ulid, exc)
                hits = []
            for hit in hits:
                node_ulid = str(hit.get("node_ulid") or hit.get("ulid") or "")
                if not node_ulid or node_ulid == src_ulid:
                    continue
                node = node_by_ulid.get(node_ulid)
                if node is None:
                    continue
                sim = float(hit.get("similarity", 0.0))
                pairs.append((node, sim))
                seen.add(node_ulid)
        # Hermetic fallback: pair against the in-run embeddings dict so the
        # fixture tests (store populated by _embed in the same run) still
        # resolve every expected edge even when the store retrieve returns
        # only the src itself or nothing.
        for dst_ulid, dst_vec in embeddings.items():
            if dst_ulid == src_ulid or dst_ulid in seen:
                continue
            sim = cosine_similarity(src_vec, dst_vec)
            pairs.append((node_by_ulid[dst_ulid], sim))
        return pairs

    def _classify_relation(self, state: LinkerState) -> LinkerState:
        """Classify each retrieved pair into QUALIFIES | CONTRADICTS | EXPLAINS.

        Keyword-first: deterministic verdict for fixture texts. When the
        keyword verdict is NONE and a ``judgment_fn`` is wired, escalate to
        ``fany_llm.judgment``. Pairs that classify as NONE are dropped.
        """
        retrieved: list[dict[str, Any]] = state.get("retrieved", [])
        classified: list[dict[str, Any]] = []
        for pair in retrieved:
            src = pair["from"]
            dst = pair["to"]
            text = _node_text(dst)
            relation, conf, via = self._classify_pair(src, dst, text)
            if relation == "NONE" or conf < 0.5:
                continue
            evidence = [
                {
                    "document_ulid": dst.get("source_document_ulid"),
                    "page": dst.get("page"),
                    "quote": text[:200],
                }
            ]
            classified.append(
                {
                    "from_ulid": src.get("ulid"),
                    "to_ulid": dst.get("ulid"),
                    "relation": relation,
                    "confidence": float(conf),
                    "evidence": evidence,
                    "quote": text[:200],
                    "via": via,
                    "similarity": pair.get("similarity", 0.0),
                }
            )
        progress = dict(state.get("progress", {}))
        progress["classified"] = len(classified)
        return {"classified": classified, "progress": progress}

    def _classify_pair(
        self, src: dict[str, Any], dst: dict[str, Any], text: str
    ) -> tuple[str, float, str]:
        """Keyword-first, LLM-fallback classification for one pair."""
        relation, conf = keyword_verdict(text)
        if relation != "NONE":
            return relation, conf, "keyword"
        if self.judgment_fn is not None:
            return llm_verdict(src, dst, judgment_fn=self.judgment_fn)
        return "NONE", 0.0, "none"

    def _write_edges(self, state: LinkerState) -> LinkerState:
        """Write QUALIFIES|CONTRADICTS|EXPLAINS edges (idempotent)."""
        classified: list[dict[str, Any]] = state.get("classified", [])
        written: list[dict[str, Any]] = []
        errors: list[str] = list(state.get("errors", []))
        for edge in classified:
            relation = edge["relation"]
            if relation not in LINKER_RELATIONS:
                continue
            from_ulid = edge["from_ulid"]
            to_ulid = edge["to_ulid"]
            if not from_ulid or not to_ulid:
                continue
            try:
                self.registry.link(
                    from_ulid,
                    to_ulid,
                    relation,
                    confidence=edge.get("confidence"),
                    quote=edge.get("quote"),
                    evidence=edge.get("evidence"),
                )
                written.append(
                    {
                        "from": from_ulid,
                        "to": to_ulid,
                        "relation": relation,
                        "confidence": edge.get("confidence"),
                    }
                )
            except Exception as exc:
                errors.append(f"{from_ulid}->{to_ulid}:{relation}: {exc}")
        progress = dict(state.get("progress", {}))
        progress["written"] = len(written)
        return {
            "written": written,
            "errors": errors,
            "status": "linked",
            "progress": progress,
        }

    def _enrich_line_items(self, state: LinkerState) -> LinkerState:
        """Attach disclosure-derived + prior-period amounts to line items.

        AGENTS_03 follow-up: the linker already writes QUALIFIES /
        CONTRADICTS / EXPLAINS edges; this node derives the structured
        ``extra`` fields the downstream rules + specialists consume
        (``prior_value``, ``related_party_amount``, ``one_off``) from the
        disclosures + prior annual report the candidates surfaced, so a
        production run surfaces the PRD red flags without a test-side
        helper. Idempotent: re-running on an already-enriched slice is a
        no-op (the registry merge keeps existing keys).
        """
        deal_id = state.get("deal_id", "")
        try:
            graph_slice = self.registry.query(deal_id=deal_id, depth=3, limit=500)
            enrich_line_items(graph_slice, updater=self.registry)
        except Exception as exc:
            errors = list(state.get("errors", []))
            errors.append(f"enrich_line_items: {exc}")
            return {"errors": errors}
        progress = dict(state.get("progress", {}))
        progress["enriched"] = 1
        return {"progress": progress}

    # ----------------------------------------------------------- compile
    def _build(self) -> Any:
        graph = StateGraph(LinkerState)
        graph.add_node("extract_candidates", self._extract_candidates)
        graph.add_node("embed", self._embed)
        graph.add_node("retrieve_candidates", self._retrieve_candidates)
        graph.add_node("classify_relation", self._classify_relation)
        graph.add_node("write_edges", self._write_edges)
        graph.add_node("enrich_line_items", self._enrich_line_items)
        graph.add_edge(START, "extract_candidates")
        graph.add_edge("extract_candidates", "embed")
        graph.add_edge("embed", "retrieve_candidates")
        graph.add_edge("retrieve_candidates", "classify_relation")
        graph.add_edge("classify_relation", "write_edges")
        graph.add_edge("write_edges", "enrich_line_items")
        graph.add_edge("enrich_line_items", END)
        return graph.compile(checkpointer=self.checkpointer)

    def run(self, deal_id: str, run_id: str, document_ulids: list[str]) -> LinkerState:
        """Invoke the linker graph for one deal; return final state."""
        initial: LinkerState = {
            "deal_id": deal_id,
            "run_id": run_id,
            "document_ulids": list(document_ulids),
            "candidates": [],
            "embeddings": {},
            "retrieved": [],
            "classified": [],
            "written": [],
            "errors": [],
            "status": "started",
            "progress": {},
        }
        config = {"configurable": {"thread_id": f"linker:{deal_id}:{run_id}"}}
        result: LinkerState = self._app.invoke(initial, config=config)
        return result


def _default_vector_store() -> VectorStore:
    """Construct the process-wide vector store from env (FULL_REVIEW_1 C1).

    Hermetic default: :class:`InMemoryVectorStore` (no live postgres). When
    ``FANY_VECTOR_STORE_DSN`` (or the shared ``POSTGRES_DSN``) is set and
    ``FANY_USE_VECTOR_STORE=1`` is opted in, the pgvector backend is used so
    retrieval accumulates across deals. The opt-in keeps the hermetic test
    suite untouched (the store is always in-memory unless infra is wired).
    """
    if not FANY_USE_VECTOR_STORE:
        return InMemoryVectorStore()
    # Only an explicit DSN: the shared POSTGRES_DSN is set in hermetic test
    # environments with no database behind it, which turned every linker
    # upsert/retrieve into a connection-refused round-trip.
    dsn = os.environ.get("FANY_VECTOR_STORE_DSN")
    return build_vector_store(dsn=dsn, use_memory=not dsn)


__all__ = [
    "CandidateEdge",
    "ClassifiedEdge",
    "LinkerGraph",
    "LinkerState",
    "parse_relation",
]
