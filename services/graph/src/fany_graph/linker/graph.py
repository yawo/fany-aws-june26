"""LangGraph cross-document linker (AGENTS_03).

A LangGraph state machine with five nodes:
    extract_candidates -> embed -> retrieve_candidates
        -> classify_relation -> write_edges

State is persisted per deal via the LangGraph checkpointer so a killed run
resumes from the last checkpoint without re-writing existing nodes/edges.
The compiled graph is invoked once per deal by the extraction run pipeline
(:mod:`fany_graph.run`).
"""

from __future__ import annotations

import logging
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from fany_graph.extraction.models import LINKER_RELATIONS
from fany_graph.linker.embeddings import (
    Embedder,
    build_embedder,
    cosine_similarity,
)
from fany_graph.linker.judgment import (
    keyword_verdict,
    llm_verdict,
)
from fany_graph.linker.state import (
    CandidateEdge,
    ClassifiedEdge,
    LinkerState,
    parse_relation,
)
from fany_graph.registry import GraphRegistry

log = logging.getLogger("fany_graph.linker")

#: Min cosine similarity for a candidate pair to be classified.
SIM_THRESHOLD = 0.05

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
    ) -> None:
        self.registry = registry
        self.embedder = embedder or build_embedder(use_cohere=use_cohere)
        self.judgment_fn = judgment_fn
        self.sim_threshold = sim_threshold
        self.max_candidates = max_candidates
        self.checkpointer = checkpointer if checkpointer is not None else MemorySaver()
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
        """Embed each candidate's text with the configured embedder."""
        candidates: list[dict[str, Any]] = state.get("candidates", [])
        texts = [_node_text(n) for n in candidates]
        vectors = self.embedder.embed(texts) if texts else []
        embeddings = {str(n.get("ulid", "")): v for n, v in zip(candidates, vectors, strict=True)}
        progress = dict(state.get("progress", {}))
        progress["embedded"] = len(embeddings)
        return {"embeddings": embeddings, "progress": progress}

    def _retrieve_candidates(self, state: LinkerState) -> LinkerState:
        """Pair candidates whose cosine similarity exceeds the threshold.

        Each LineItem is paired with every non-LineItem candidate (Footnote,
        Disclosure, ManagementStatement, ExternalSignal) whose text is similar
        enough to plausibly reference it. Pairs are capped at
        :attr:`max_candidates` to bound LLM cost.
        """
        embeddings: dict[str, list[float]] = state.get("embeddings", {})
        candidates: list[dict[str, Any]] = state.get("candidates", [])
        retrieved: list[dict[str, Any]] = []
        for src in candidates:
            if _node_label(src) != "LineItem":
                continue
            src_vec = embeddings.get(str(src.get("ulid", "")), [])
            for dst in candidates:
                if dst is src:
                    continue
                if _node_label(dst) == "LineItem":
                    continue
                dst_vec = embeddings.get(str(dst.get("ulid", "")), [])
                sim = cosine_similarity(src_vec, dst_vec)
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
        progress = dict(state.get("progress", {}))
        progress["retrieved"] = len(retrieved)
        return {"retrieved": retrieved, "progress": progress}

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
            except Exception as exc:  # noqa: BLE001 - one bad edge must not kill the run
                errors.append(f"{from_ulid}->{to_ulid}:{relation}: {exc}")
        progress = dict(state.get("progress", {}))
        progress["written"] = len(written)
        return {
            "written": written,
            "errors": errors,
            "status": "linked",
            "progress": progress,
        }

    # ----------------------------------------------------------- compile
    def _build(self) -> Any:
        graph = StateGraph(LinkerState)
        graph.add_node("extract_candidates", self._extract_candidates)
        graph.add_node("embed", self._embed)
        graph.add_node("retrieve_candidates", self._retrieve_candidates)
        graph.add_node("classify_relation", self._classify_relation)
        graph.add_node("write_edges", self._write_edges)
        graph.add_edge(START, "extract_candidates")
        graph.add_edge("extract_candidates", "embed")
        graph.add_edge("embed", "retrieve_candidates")
        graph.add_edge("retrieve_candidates", "classify_relation")
        graph.add_edge("classify_relation", "write_edges")
        graph.add_edge("write_edges", END)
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


__all__ = [
    "CandidateEdge",
    "ClassifiedEdge",
    "LinkerGraph",
    "LinkerState",
    "parse_relation",
]
