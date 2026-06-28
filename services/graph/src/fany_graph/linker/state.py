"""LangGraph linker state + relation classification (AGENTS_03).

The linker is a LangGraph state machine with five nodes (AGENTS_03):
    extract_candidates -> embed -> retrieve_candidates
        -> classify_relation -> write_edges

State is persisted per deal via the LangGraph checkpointer (SQLite-backed in
dev/CI, Redis-backed in production) so a killed run resumes from the last
checkpoint without re-writing existing nodes/edges (resumability success
criterion).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

#: Relations the classify_relation node can output.
Relation = Literal["QUALIFIES", "CONTRADICTS", "EXPLAINS", "NONE"]


#: A candidate edge produced by retrieve_candidates.
@dataclass
class CandidateEdge:
    from_node: dict[str, Any]
    to_node: dict[str, Any]
    similarity: float
    reason: str = ""  # why this pair was retrieved


@dataclass
class ClassifiedEdge:
    from_ulid: str
    to_ulid: str
    relation: Relation
    confidence: float
    evidence: list[dict[str, Any]] = field(default_factory=list)
    quote: str | None = None
    rationale: str = ""


class LinkerState(TypedDict, total=False):
    """Persisted state of a single linker run for one deal.

    TypedDict (not a dataclass) so LangGraph can serialise it through the
    checkpointer. All fields are JSON-serialisable primitives.
    """

    deal_id: str
    run_id: str
    document_ulids: list[str]
    candidates: list[dict[str, Any]]
    embeddings: dict[str, list[float]]
    retrieved: list[dict[str, Any]]
    classified: list[dict[str, Any]]
    written: list[dict[str, Any]]
    errors: list[str]
    status: str
    progress: dict[str, int]


def parse_relation(raw: Any) -> Relation:
    """Coerce a raw LLM/keyword verdict into a Relation, defaulting to NONE."""
    if raw is None:
        return "NONE"
    text = str(raw).strip().upper()
    if text.startswith("CONTRADICT"):
        return "CONTRADICTS"
    if text.startswith("QUALIF"):
        return "QUALIFIES"
    if text.startswith("EXPLAIN"):
        return "EXPLAINS"
    return "NONE"


def relation_keyword_hints(text: str) -> Relation:
    """Deterministic keyword-based relation guess (LLM fallback / sanity check).

    The classify_relation node uses this for a fast, offline verdict on fixture
    texts, then optionally escalates to ``fany_llm.judgment`` for ambiguous
    cases. Returns ``NONE`` when no keyword pattern matches.
    """
    lowered = text.lower()
    contradicts = (
        "contradict",
        "inconsistent",
        "however",
        "dispute",
        "differs",
        "incorrect",
        "overstated",
        "understated",
        "restated downward",
        "misstat",
    )
    qualifies = (
        "note",
        "footnote",
        "comprises",
        "includes",
        "of which",
        "consists of",
        "broken down",
        "whereof",
        "consists",
        "comprises",
    )
    explains = (
        "due to",
        "because",
        "explained",
        "driven by",
        "result of",
        "reflects",
        "attributable",
        "main reason",
        "factor",
    )
    if any(k in lowered for k in contradicts):
        return "CONTRADICTS"
    if any(k in lowered for k in qualifies):
        return "QUALIFIES"
    if any(k in lowered for k in explains):
        return "EXPLAINS"
    return "NONE"
