"""Additive schema migrations for the financial-entity graph.

The schema is additive only across versions (AGENTS_02): a migration may add
node labels, edge types, or properties but must never drop or rename an
existing one. The versioning test asserts that a node written under schema v1
is still readable after a v2 additive migration.
"""

from __future__ import annotations

from dataclasses import dataclass

from fany_graph.schema.constants import SCHEMA_VERSION
from fany_graph.schema.types import EDGE_TYPES, NODE_LABELS


@dataclass(frozen=True)
class Migration:
    version: str
    description: str
    added_node_labels: tuple[str, ...] = ()
    added_edge_types: tuple[str, ...] = ()
    added_props: tuple[str, ...] = ()


#: The v1.0.0 seed labels (everything except ExternalSignal, which was added
#: additively in v1.1.0). This keeps the migration history coherent: a node
#: written under v1.0.0 predates the ExternalSignal label.
_SEED_LABELS = tuple(label for label in NODE_LABELS if label != "ExternalSignal")
_SEED_EDGES = tuple(edge for edge in EDGE_TYPES if edge != "EXPLAINS")


#: Migration history. Append-only; never reorder or delete rows. Each row
#: records what it *added*; the cumulative set up to a version is what
#: ``node_labels_at`` / ``edge_types_at`` return.
MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version="1.0.0",
        description="Seed schema: Company, ReportingPeriod, Statement, LineItem, "
        "Footnote, Disclosure, ManagementStatement, Adjustment, Flag, SourceDocument; "
        "edges REPORTS, CONTAINS, QUALIFIES, CONTRADICTS, ADJUSTED_TO, SOURCED_FROM, REFERS_TO.",
        added_node_labels=_SEED_LABELS,
        added_edge_types=_SEED_EDGES,
    ),
    Migration(
        version="1.1.0",
        description="Additive: ExternalSignal node label + EXPLAINS edge for the "
        "cross-document linker (AGENTS_03) + extractor_version provenance prop. "
        "No existing label/type removed or renamed; a node written under v1.0.0 "
        "is still readable under v1.1.0.",
        added_node_labels=("ExternalSignal",),
        added_edge_types=("EXPLAINS",),
        added_props=("extractor_version",),
    ),
    Migration(
        version="1.2.0",
        description="Additive: LineItem.period (fiscal period of the value) so reported "
        "figures are computed per period instead of summed across years "
        "(REVIEW_OPUS_OCT C1).",
        added_props=("period",),
    ),
)


def latest_version() -> str:
    """Return the highest migration version (== SCHEMA_VERSION)."""
    return SCHEMA_VERSION


def node_labels_at(version: str) -> set[str]:
    """Return all node labels known at ``version`` (cumulative, additive)."""
    labels: set[str] = set()
    for migration in MIGRATIONS:
        labels.update(migration.added_node_labels)
        if migration.version == version:
            break
    return labels


def edge_types_at(version: str) -> set[str]:
    """Return all edge types known at ``version`` (cumulative, additive)."""
    edges: set[str] = set()
    for migration in MIGRATIONS:
        edges.update(migration.added_edge_types)
        if migration.version == version:
            break
    return edges


def is_compatible(stored_schema_version: str) -> bool:
    """A node written under any prior additive version is still readable.

    The versioning invariant: migrations never drop or rename, so a node
    written under v1.0.0 is still readable under v1.1.0. This returns True for
    any version <= SCHEMA_VERSION that appears in the migration history.
    """
    known = {m.version for m in MIGRATIONS}
    return stored_schema_version in known
