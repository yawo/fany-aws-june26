"""Cross-document linker subpackage (AGENTS_03).

LangGraph state machine that connects numbers in financial statements to
footnotes, management discussion, and external news that
qualify/contradict/explain them. Writes QUALIFIES | CONTRADICTS | EXPLAINS
edges via AGENTS_02's graph write API (:meth:`GraphRegistry.link`).
"""

from __future__ import annotations

from fany_graph.linker.embeddings import (
    BGE3Embedder,
    CohereEmbedder,
    Embedder,
    LocalHashEmbedder,
    build_embedder,
    cosine_similarity,
)
from fany_graph.linker.enrichment import enrich_line_items
from fany_graph.linker.graph import LinkerGraph
from fany_graph.linker.judgment import keyword_verdict, llm_verdict
from fany_graph.linker.state import (
    CandidateEdge,
    ClassifiedEdge,
    LinkerState,
    Relation,
    parse_relation,
    relation_keyword_hints,
)

__all__ = [
    "BGE3Embedder",
    "CandidateEdge",
    "ClassifiedEdge",
    "CohereEmbedder",
    "Embedder",
    "LinkerGraph",
    "enrich_line_items",
    "LinkerState",
    "LocalHashEmbedder",
    "Relation",
    "build_embedder",
    "cosine_similarity",
    "keyword_verdict",
    "llm_verdict",
    "parse_relation",
    "relation_keyword_hints",
]
