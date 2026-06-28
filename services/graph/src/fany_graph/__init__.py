"""fany-graph: Layer 2 graph schema + IFRS normalisation service.

Owns the proprietary financial-entity graph schema in FalkorDB and the IFRS
normalisation mapping that converts reported line items into canonical IFRS
names across European accounting conventions (AGENTS_02).
"""

from __future__ import annotations

from fany_graph.api import create_app
from fany_graph.ids import deterministic_id
from fany_graph.ifrs import IFRSNormaliser, NormalisationResult
from fany_graph.registry import GraphRegistry
from fany_graph.schema import (
    EDGE_TYPES,
    MIGRATIONS,
    NODE_LABELS,
    SCHEMA_VERSION,
    STATEMENT_KINDS,
    EdgeProps,
    EdgeType,
    NodeLabel,
    NodeProps,
    is_compatible,
    latest_version,
    validate_edge,
    validate_node,
)
from fany_graph.store import (
    FalkorDBGraphStore,
    GraphStore,
    InMemoryGraphStore,
    build_store,
)

__all__ = [
    "EDGE_TYPES",
    "EdgeProps",
    "EdgeType",
    "FalkorDBGraphStore",
    "GraphRegistry",
    "GraphStore",
    "IFRSNormaliser",
    "InMemoryGraphStore",
    "MIGRATIONS",
    "NODE_LABELS",
    "NodeLabel",
    "NodeProps",
    "NormalisationResult",
    "SCHEMA_VERSION",
    "STATEMENT_KINDS",
    "build_store",
    "create_app",
    "deterministic_id",
    "is_compatible",
    "latest_version",
    "validate_edge",
    "validate_node",
]
