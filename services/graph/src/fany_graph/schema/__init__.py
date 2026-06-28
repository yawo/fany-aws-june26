"""Graph schema package (AGENTS_02).

Public surface:
    NodeLabel, EdgeType       — enums for node labels / edge types.
    NodeProps, EdgeProps      — canonical property sets + validators.
    validate_node, validate_edge — strict schema validation for the write API.
    SCHEMA_VERSION, MIGRATIONS, latest_version, is_compatible — versioning.
"""

from __future__ import annotations

from fany_graph.schema.constants import SCHEMA_VERSION
from fany_graph.schema.migrations import (
    MIGRATIONS,
    edge_types_at,
    is_compatible,
    latest_version,
    node_labels_at,
)
from fany_graph.schema.types import (
    EDGE_TYPES,
    NODE_LABELS,
    STATEMENT_KINDS,
    EdgeProps,
    EdgeType,
    NodeLabel,
    NodeProps,
    validate_edge,
    validate_node,
)

__all__ = [
    "EDGE_TYPES",
    "EdgeProps",
    "EdgeType",
    "MIGRATIONS",
    "NODE_LABELS",
    "NodeLabel",
    "NodeProps",
    "SCHEMA_VERSION",
    "STATEMENT_KINDS",
    "edge_types_at",
    "is_compatible",
    "latest_version",
    "node_labels_at",
    "validate_edge",
    "validate_node",
]
