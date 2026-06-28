"""Shared fixtures for extraction tests (AGENTS_03).

Hermetic: in-memory graph store, repo IFRS data, local-hash embedder, a
deterministic judgment function, and fixture Docling payloads covering a
qualifying footnote, a contradicting news article, and provenance.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fany_graph.ifrs import IFRSNormaliser
from fany_graph.linker.embeddings import LocalHashEmbedder
from fany_graph.registry import GraphRegistry
from fany_graph.run import RunTracker
from fany_graph.store import InMemoryGraphStore

#: Repo data root (data/ifrs holds the canonical taxonomy + mappings).
DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "ifrs"

#: Deterministic ULIDs for fixtures so provenance assertions are stable.
ANNUAL_DOC_ULID = "01J0DOCANNUAL00000000000A"
NEWS_DOC_ULID = "01J0DOCNEWS000000000000B"
DEAL_ID = "01J0DEALFIXTURE0000000000AA"


@pytest.fixture
def data_root() -> Path:
    return DATA_ROOT


@pytest.fixture
def ifrs(data_root: Path) -> IFRSNormaliser:
    return IFRSNormaliser(data_root=data_root)


@pytest.fixture
def store() -> InMemoryGraphStore:
    return InMemoryGraphStore()


@pytest.fixture
def registry(store: InMemoryGraphStore, ifrs: IFRSNormaliser) -> GraphRegistry:
    return GraphRegistry(store=store, ifrs=ifrs)


@pytest.fixture
def tracker() -> RunTracker:
    return RunTracker()


@pytest.fixture
def embedder() -> LocalHashEmbedder:
    return LocalHashEmbedder()


def judgment_fn(category: str, messages: list[dict[str, str]]) -> str:
    """Deterministic LLM stand-in for the ``judgment`` category.

    Inspects the prompt text for the figure + statement and returns a verdict
    in the ``RELATION=<...>;CONF=<0-1>`` contract so the linker can parse it.
    """
    content = messages[-1]["content"] if messages else ""
    lowered = content.lower()
    if "contradict" in lowered or "dispute" in lowered or "overstated" in lowered:
        return "RELATION=CONTRADICTS;CONF=0.85"
    if "comprises" in lowered or "includes" in lowered or "qualifies" in lowered:
        return "RELATION=QUALIFIES;CONF=0.85"
    if "due to" in lowered or "because" in lowered or "driven" in lowered:
        return "RELATION=EXPLAINS;CONF=0.85"
    return "RELATION=NONE;CONF=0.0"


@pytest.fixture
def judgment_fn_fixture() -> judgment_fn:  # type: ignore[valid-type]
    return judgment_fn


@pytest.fixture
def annual_report_payload() -> dict:
    """Docling-style payload: P&L table + a footnote qualifying revenue.

    The footnote text mentions the canonical "Revenue" name so the linker
    retrieves the line item -> footnote pair and classifies it as QUALIFIES.
    """
    return {
        "kind": "annual_report",
        "pages": 5,
        "tables": [
            {
                "caption": "Consolidated Profit and Loss Statement",
                "page": 4,
                "rows": [
                    ["Chiffre d'affaires", "1.234,56"],
                    ["Résultat net", "500,00"],
                ],
            }
        ],
        "text_blocks": [
            {
                "page": 5,
                "text": (
                    "Note 1: Revenue comprises export sales of EUR 1.0m and "
                    "domestic sales of EUR 0.2m."
                ),
            },
            {
                "page": 5,
                "text": (
                    "Note 2: Result reflects a tax restated downward due to a "
                    "dispute with the tax authority."
                ),
            },
        ],
    }


@pytest.fixture
def news_contradiction_payload() -> dict:
    """Docling-style news article contradicting the reported revenue figure."""
    return {
        "kind": "news",
        "pages": 1,
        "text_blocks": [
            {
                "page": 1,
                "text": (
                    "ACME whistleblower: revenue was overstated and the reported "
                    "Revenue figure is inconsistent with internal sales records."
                ),
            }
        ],
        "extra": {"source": "press_release", "url": "https://example.test/acme"},
    }


class InMemoryDocumentLoader:
    """In-memory DocumentLoader for the run pipeline (no HTTP)."""

    def __init__(self, docs: dict[str, dict]) -> None:
        self._docs = docs

    def load_deal_documents(self, deal_id: str) -> list[dict]:
        return [
            {"document_ulid": ulid, "deal_id": deal_id, "kind": d["kind"], "payload": d}
            for ulid, d in self._docs.items()
        ]

    def load_document(self, document_ulid: str) -> dict:
        return self._docs.get(document_ulid, {})


@pytest.fixture
def in_memory_loader_factory():
    return InMemoryDocumentLoader
