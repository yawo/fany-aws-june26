"""Shared fixtures for agent harness tests (AGENTS_05).

Hermetic: in-memory specialist registry + capturing audit bus + sqlite
checkpointer. No live Redis, no docker, no live graph/rules services.
"""

from __future__ import annotations

from typing import Any

import pytest
from fany_agents.harness import (
    AgentsRunner,
    CapturingAuditBus,
)
from fany_agents.harness.checkpointer import build_sqlite_checkpointer as _sqlite
from fany_agents.protocol import Adjustment, AgentResult, Flag
from fany_agents.router import InMemorySpecialistRegistry


class StubSpecialist:
    """A stub specialist AGENTS_06 would implement.

    Deterministic: returns a fixed AgentResult so the router/aggregation tests
    are hermetic. ``raise_on_call`` simulates a failing specialist.
    """

    def __init__(
        self,
        name: str,
        *,
        confidence: float = 0.8,
        adjustments: int = 0,
        flags: int = 0,
        raise_on_call: bool = False,
    ) -> None:
        self.name = name
        self._confidence = confidence
        self._n_adj = adjustments
        self._n_flags = flags
        self._raise = raise_on_call

    def run(
        self,
        *,
        deal_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]],
        rule_flags: list[dict[str, Any]],
        context: dict[str, Any] | None = None,
    ) -> AgentResult:
        if self._raise:
            raise RuntimeError(f"{self.name} boom")
        nodes = graph_slice.get("nodes", [])
        line_items = [n for n in nodes if isinstance(n, dict) and n.get("label") == "LineItem"]
        target = str(line_items[0].get("ulid", "")) if line_items else "01J0LI000000000000000000"
        adjustments = [
            Adjustment(
                line_item_ulid=target,
                delta_amount=-10_000.0 * (i + 1),
                rationale=f"{self.name} adjustment {i}",
                confidence=self._confidence,
                source_refs=[target],
            )
            for i in range(self._n_adj)
        ]
        flags = [
            Flag(
                target_ulid=target,
                category=f"{self.name}_flag",
                materiality="medium",
                confidence=self._confidence,
                recommended_verification=f"verify {self.name} flag {i}",
                source_refs=[target],
            )
            for i in range(self._n_flags)
        ]
        return AgentResult(
            agent_name=self.name,
            adjustments=adjustments,
            flags=flags,
            confidence=self._confidence,
            rationale=f"{self.name} ran",
        )


@pytest.fixture
def audit_bus() -> CapturingAuditBus:
    return CapturingAuditBus()


@pytest.fixture
def sqlite_checkpointer() -> Any:
    return _sqlite(path=":memory:")


@pytest.fixture
def registry() -> InMemorySpecialistRegistry:
    return InMemorySpecialistRegistry()


@pytest.fixture
def runner(
    registry: InMemorySpecialistRegistry,
    audit_bus: CapturingAuditBus,
    sqlite_checkpointer: Any,
) -> AgentsRunner:
    return AgentsRunner(
        registry=registry,
        audit_bus=audit_bus,
        checkpointer=sqlite_checkpointer,
    )


def bs_graph() -> dict[str, Any]:
    """A balance-sheet fixture graph (routes to balance_sheet + working_capital)."""
    return {
        "nodes": [
            {
                "ulid": "01J0LI0000000000000000BS",
                "label": "LineItem",
                "canonical_ifrs": "Goodwill",
                "reported_label": "Goodwill",
                "value": 5_000_000.0,
                "currency": "EUR",
                "statement_kind": "bs",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 3,
            },
        ],
        "edges": [],
    }


def pl_graph() -> dict[str, Any]:
    """A P&L fixture graph (routes to expense + revenue specialists)."""
    return {
        "nodes": [
            {
                "ulid": "01J0LI000000000000000REV",
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "reported_label": "Revenue",
                "value": 10_000_000.0,
                "currency": "EUR",
                "statement_kind": "pl",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 1,
            },
            {
                "ulid": "01J0LI000000000000000EXP",
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "reported_label": "Operating expenses",
                "value": 250_000.0,
                "currency": "EUR",
                "statement_kind": "pl",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 1,
                "extra": {"one_off": True},
            },
        ],
        "edges": [],
    }
