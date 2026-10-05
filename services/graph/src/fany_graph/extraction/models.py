"""Extraction data models (AGENTS_03).

Typed payloads produced by the extractors and consumed by the LangGraph linker.
Every extracted entity carries page-level provenance so the linker can write
``source_document_ulid`` + ``page`` on every node (AGENTS_03 success criterion:
"Every written node has non-null source_document_ulid and page").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Extracted entity types that carry provenance (AGENTS_03).
EXTRACTED_LABELS: tuple[str, ...] = (
    "LineItem",
    "Footnote",
    "Disclosure",
    "ManagementStatement",
    "ExternalSignal",
)

#: Edge relations the linker can establish (AGENTS_03 linker contract).
LINKER_RELATIONS: tuple[str, ...] = ("QUALIFIES", "CONTRADICTS", "EXPLAINS")


@dataclass(frozen=True)
class Provenance:
    """Page-level provenance for an extracted entity."""

    source_document_ulid: str
    page: int
    bbox: tuple[float, float, float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "source_document_ulid": self.source_document_ulid,
            "page": self.page,
        }
        if self.bbox is not None:
            out["bbox"] = list(self.bbox)
        return out


@dataclass
class ExtractedLineItem:
    """A reported line item with an IFRS-normalised canonical name."""

    reported_label: str
    canonical_ifrs: str | None
    ifrs_confidence: float
    ifrs_rule_id: str | None
    ifrs_status: str
    ifrs_via: str
    value: float | None
    currency: str | None
    statement_kind: str
    jurisdiction: str
    provenance: Provenance
    #: Fiscal period this value is for ("2018", "2018-Q3"); None when undated.
    period: str | None = None
    #: Derived fields (prior_value, prior_period, comparatives, scale).
    extra: dict[str, Any] = field(default_factory=dict)

    def to_node(self) -> dict[str, Any]:
        return {
            "label": "LineItem",
            "name": self.canonical_ifrs or self.reported_label,
            "reported_label": self.reported_label,
            "canonical_ifrs": self.canonical_ifrs,
            "ifrs_confidence": self.ifrs_confidence,
            "ifrs_rule_id": self.ifrs_rule_id,
            "ifrs_status": self.ifrs_status,
            "ifrs_via": self.ifrs_via,
            "value": self.value,
            "currency": self.currency,
            "statement_kind": self.statement_kind,
            "jurisdiction": self.jurisdiction,
            "period": self.period,
            "extra": dict(self.extra),
            **self.provenance.to_dict(),
        }


@dataclass
class ExtractedFootnote:
    """A footnote referencing one or more line items."""

    text: str
    references: list[str]  # reported labels / canonical names it qualifies
    provenance: Provenance

    def to_node(self) -> dict[str, Any]:
        return {
            "label": "Footnote",
            "name": self.text[:80],
            "extra": {"text": self.text, "references": list(self.references)},
            **self.provenance.to_dict(),
        }


@dataclass
class ExtractedDisclosure:
    """A disclosure section (policies, contingent liabilities, etc.)."""

    title: str
    text: str
    references: list[str]
    provenance: Provenance

    def to_node(self) -> dict[str, Any]:
        return {
            "label": "Disclosure",
            "name": self.title,
            "extra": {"text": self.text, "references": list(self.references)},
            **self.provenance.to_dict(),
        }


@dataclass
class ExtractedManagementStatement:
    """An MD&A sentence referencing financial figures."""

    text: str
    references: list[str]
    provenance: Provenance

    def to_node(self) -> dict[str, Any]:
        return {
            "label": "ManagementStatement",
            "name": self.text[:80],
            "extra": {"text": self.text, "references": list(self.references)},
            **self.provenance.to_dict(),
        }


@dataclass
class ExtractedExternalSignal:
    """A news/press item ingested as an external_signal node."""

    title: str
    text: str
    source: str  # e.g. "reuters", "press_release"
    url: str | None
    provenance: Provenance

    def to_node(self) -> dict[str, Any]:
        return {
            "label": "ExternalSignal",
            "name": self.title,
            "extra": {
                "text": self.text,
                "source": self.source,
                "url": self.url,
            },
            **self.provenance.to_dict(),
        }


@dataclass
class ExtractionOutput:
    """Aggregated extraction output for one document."""

    document_ulid: str
    deal_id: str | None
    kind: str
    jurisdiction: str
    statement_kind: str
    line_items: list[ExtractedLineItem] = field(default_factory=list)
    footnotes: list[ExtractedFootnote] = field(default_factory=list)
    disclosures: list[ExtractedDisclosure] = field(default_factory=list)
    management: list[ExtractedManagementStatement] = field(default_factory=list)
    external_signals: list[ExtractedExternalSignal] = field(default_factory=list)

    def entities(self) -> list[dict[str, Any]]:
        """All extracted entities as node payloads (for the linker candidates)."""
        nodes: list[dict[str, Any]] = []
        nodes.extend(li.to_node() for li in self.line_items)
        nodes.extend(fn.to_node() for fn in self.footnotes)
        nodes.extend(d.to_node() for d in self.disclosures)
        nodes.extend(m.to_node() for m in self.management)
        nodes.extend(e.to_node() for e in self.external_signals)
        return nodes

    def counts(self) -> dict[str, int]:
        return {
            "line_items": len(self.line_items),
            "footnotes": len(self.footnotes),
            "disclosures": len(self.disclosures),
            "management": len(self.management),
            "external_signals": len(self.external_signals),
        }
