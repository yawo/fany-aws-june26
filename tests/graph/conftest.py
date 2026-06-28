"""Shared fixtures for graph tests (AGENTS_02).

Hermetic: in-memory store + the repo's IFRS data files. No live FalkorDB.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fany_graph.ifrs import IFRSNormaliser
from fany_graph.registry import GraphRegistry
from fany_graph.store import InMemoryGraphStore

#: Repo data root (data/ifrs holds the canonical taxonomy + mappings).
DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "ifrs"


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
