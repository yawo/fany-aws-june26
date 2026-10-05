"""FalkorDB node/edge schema for the financial-entity graph (AGENTS_02).

Node labels and edge types are the schema this service owns and exposes via
`POST /graph/entities`. The schema is additive only across versions: a node
written under schema v1 is still readable after a v2 additive migration
(versioning test invariant).

Labels and edge types are the contract published in `docs/api/graph_openapi.yaml`.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from fany_config import ULID, new_id
from pydantic import BaseModel, Field

from fany_graph.schema.constants import SCHEMA_VERSION

#: The schema is additive: a migration may add node labels/edge types/props
#: but must never drop or rename an existing one. The history lives in
#: `services/graph/src/fany_graph/schema/migrations.py`.


class NodeLabel(StrEnum):
    """Node labels in the financial-entity graph (AGENTS_02 scope)."""

    COMPANY = "Company"
    REPORTING_PERIOD = "ReportingPeriod"
    STATEMENT = "Statement"
    LINE_ITEM = "LineItem"
    FOOTNOTE = "Footnote"
    DISCLOSURE = "Disclosure"
    MANAGEMENT_STATEMENT = "ManagementStatement"
    ADJUSTMENT = "Adjustment"
    FLAG = "Flag"
    SOURCE_DOCUMENT = "SourceDocument"
    EXTERNAL_SIGNAL = "ExternalSignal"


#: Statement kinds (AGENTS_02 lists bs|pl|cf|notes|md&a|external_signal).
STATEMENT_KINDS: tuple[str, ...] = (
    "bs",
    "pl",
    "cf",
    "notes",
    "md&a",
    "external_signal",
)

#: All labels as plain strings (used by the store layer + Cypher init).
NODE_LABELS: tuple[str, ...] = tuple(label.value for label in NodeLabel)


class EdgeType(StrEnum):
    """Edge types in the financial-entity graph (AGENTS_02 scope)."""

    REPORTS = "REPORTS"
    CONTAINS = "CONTAINS"
    QUALIFIES = "QUALIFIES"
    CONTRADICTS = "CONTRADICTS"
    EXPLAINS = "EXPLAINS"
    ADJUSTED_TO = "ADJUSTED_TO"
    SOURCED_FROM = "SOURCED_FROM"
    REFERS_TO = "REFERS_TO"


EDGE_TYPES: tuple[str, ...] = tuple(edge.value for edge in EdgeType)


#: Properties every node carries.
class NodeProps(BaseModel):
    """Canonical node property set.

    Stores never serialise Python objects to the graph; everything is a
    primitive the FalkorDB client (redis-py) can write. Provenance fields
    (`source_document_ulid`, `page`, `bbox`, `extractor_version`) are populated
    by AGENTS_03 and are mandatory for extracted entities (success criterion:
    "Every written node has non-null source_document_ulid and page").
    """

    ulid: ULID = Field(default_factory=new_id)
    label: NodeLabel
    schema_version: str = SCHEMA_VERSION
    deal_id: str | None = None
    name: str | None = None
    value: float | None = None
    currency: str | None = None
    statement_kind: str | None = Field(
        default=None,
        description="Set only on Statement nodes (one of STATEMENT_KINDS).",
    )
    canonical_ifrs: str | None = Field(
        default=None,
        description="Canonical IFRS line-item name (set on LineItem by AGENTS_03).",
    )
    reported_label: str | None = Field(
        default=None, description="Original reported label before IFRS normalisation."
    )
    ifrs_confidence: float | None = None
    ifrs_rule_id: str | None = None
    jurisdiction: str | None = None
    period: str | None = Field(
        default=None,
        description="Fiscal period of a LineItem value ('2018', '2018-Q3'); schema v1.2.0.",
    )
    # Provenance (AGENTS_03).
    source_document_ulid: str | None = None
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    extractor_version: str | None = None
    # Free-form metadata bucket (additive; never reuse keys for new meanings).
    extra: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Flatten to a JSON-serialisable dict for the graph store."""
        data = self.model_dump(mode="json", exclude_none=True)
        # bbox -> list for redis-py friendliness.
        if data.get("bbox") is not None and isinstance(data["bbox"], list):
            data["bbox"] = list(data["bbox"])
        return data


class EdgeProps(BaseModel):
    """Canonical edge property set."""

    type: EdgeType
    confidence: float | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    quote: str | None = Field(default=None, description="Verbatim span (AGENTS_03 linker).")
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True)
        return data


def validate_node(label: str, props: dict[str, Any]) -> NodeProps:
    """Validate a raw node payload against the schema.

    Raises ValueError for unknown labels or invalid statement kinds. Used by
    the write API (AGENTS_02 strict schema validation success criterion).
    """
    try:
        node_label = NodeLabel(label)
    except ValueError as exc:  # pragma: no cover - exercised by write-api test
        raise ValueError(f"unknown node label {label!r}") from exc
    if node_label is NodeLabel.STATEMENT:
        kind = props.get("statement_kind")
        if kind is not None and kind not in STATEMENT_KINDS:
            raise ValueError(f"unknown statement kind {kind!r}; expected one of {STATEMENT_KINDS}")
    return NodeProps(label=node_label, **{k: v for k, v in props.items() if k != "label"})


def validate_edge(edge_type: str) -> EdgeType:
    """Validate a raw edge type against the schema."""
    try:
        return EdgeType(edge_type)
    except ValueError as exc:  # pragma: no cover - exercised by tests
        raise ValueError(f"unknown edge type {edge_type!r}") from exc
