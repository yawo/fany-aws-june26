"""Extraction subpackage (AGENTS_03).

Extracts financial entities (line items, footnote-qualified numbers,
disclosures, management statements, external signals) from Docling JSON
emitted by AGENTS_01, normalises them via AGENTS_02's IFRS service, and hands
them to the LangGraph cross-document linker (:mod:`fany_graph.linker`).
"""

from __future__ import annotations

from fany_graph.extraction.external import (
    ExtractedExternalSignal,
    external_references,
    extract_external_signal,
)
from fany_graph.extraction.footnote import (
    extract_disclosures,
    extract_footnotes,
    find_references,
)
from fany_graph.extraction.management import extract_management
from fany_graph.extraction.models import (
    EXTRACTED_LABELS,
    LINKER_RELATIONS,
    ExtractedDisclosure,
    ExtractedFootnote,
    ExtractedLineItem,
    ExtractedManagementStatement,
    ExtractionOutput,
    Provenance,
)
from fany_graph.extraction.statement import (
    infer_statement_kind,
    parse_line_item_pairs,
    parse_statement,
    to_extraction_output,
)

__all__ = [
    "EXTRACTED_LABELS",
    "ExtractedDisclosure",
    "ExtractedExternalSignal",
    "ExtractedFootnote",
    "ExtractedLineItem",
    "ExtractedManagementStatement",
    "ExtractionOutput",
    "LINKER_RELATIONS",
    "Provenance",
    "extract_disclosures",
    "extract_external_signal",
    "extract_footnotes",
    "extract_management",
    "external_references",
    "find_references",
    "infer_statement_kind",
    "parse_line_item_pairs",
    "parse_statement",
    "to_extraction_output",
]
