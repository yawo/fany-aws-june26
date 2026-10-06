"""Portfolio monitoring runs on the engine (REVIEW_OPUS_OCT H1, M-Real gate #6).

One portfolio company, two quarterly filings: each quarter goes through the
real extraction -> rules -> specialists pipeline, and each run's
AdjustedFinancials becomes the quarter's snapshot. Typed-in numbers stay
"unverified" and are never billed.
"""

from __future__ import annotations

from typing import Any

from fany_agents.harness import AgentsRunner
from fany_agents.harness.checkpointer import build_sqlite_checkpointer
from fany_agents.specialists import default_registry
from fany_dashboard.portfolio import PortfolioCompany, PortfolioStore, is_engine_derived
from fany_graph.ifrs import IFRSNormaliser
from fany_graph.linker.embeddings import LocalHashEmbedder
from fany_graph.registry import GraphRegistry
from fany_graph.run import DocumentRecord, ExtractionPipeline, RunTracker
from fany_graph.store import InMemoryGraphStore

FUND, COMPANY, DEAL = "fund-1", "co-1", "01J0DEALMONITOR0000000001"


def _quarter(q: int, revenue: str, prior_revenue: str, ebit: str, da: str) -> dict[str, Any]:
    return {
        "kind": "interim_report",
        "tables": [
            {
                "caption": "Interim consolidated income statement (in EUR thousand)",
                "page": 3,
                "rows": [
                    ["", f"Q{q} 2026", f"Q{q} 2025"],
                    ["Revenue", revenue, prior_revenue],
                    ["Personnel expenses", "(4,100)", "(3,900)"],
                    ["Depreciation and amortisation", f"({da})", "(700)"],
                    ["Operating profit", ebit, "1,050"],
                ],
            }
        ],
        "text_blocks": [],
    }


def _engine_snapshot(records: list[DocumentRecord], run_id: str) -> dict[str, Any]:
    ifrs = IFRSNormaliser()
    registry = GraphRegistry(store=InMemoryGraphStore(), ifrs=ifrs)
    ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=None,  # type: ignore[arg-type]
        tracker=RunTracker(),
        embedder=LocalHashEmbedder(),
        use_cohere=False,
        checkpointer=build_sqlite_checkpointer(path=":memory:"),
    ).run(DEAL, documents=records, run_id=run_id)
    runner = AgentsRunner(
        registry=default_registry(), checkpointer=build_sqlite_checkpointer(path=":memory:")
    )
    state = runner.start_run(
        DEAL, graph_slice=registry.query(deal_id=DEAL, depth=3, limit=500), run_id=run_id
    )
    assert state.adjusted_financials
    return dict(state.adjusted_financials)


def test_two_quarterly_filings_give_two_engine_derived_snapshots() -> None:
    q1 = DocumentRecord(
        "01J0DOCMONQ1000000000000001",
        DEAL,
        "interim_report",
        "EN",
        _quarter(1, "12,000", "10,500", "1,400", "800"),
    )
    q2 = DocumentRecord(
        "01J0DOCMONQ2000000000000001",
        DEAL,
        "interim_report",
        "EN",
        _quarter(2, "12,600", "11,000", "1,500", "820"),
    )
    store = PortfolioStore()
    store.add_company(PortfolioCompany(id=COMPANY, fund_id=FUND, name="Target GmbH"))

    first = _engine_snapshot([q1], "01J0RUNMONQ10000000000001")
    second = _engine_snapshot([q1, q2], "01J0RUNMONQ20000000000001")  # incremental run
    assert first["reported"]["period"] == "2026-Q1"
    assert second["reported"]["period"] == "2026-Q2"
    # Engine EBITDA = EBIT + D&A of the quarter, in units (EUR thousand x 1,000).
    assert first["reported"]["ebitda"] == 2_200_000.0
    assert second["reported"]["ebitda"] == 2_320_000.0

    store.record_snapshot(FUND, COMPANY, period="2026-Q1", adjusted_financials=first, deal_id=DEAL)
    store.record_snapshot(FUND, COMPANY, period="2026-Q2", adjusted_financials=second, deal_id=DEAL)
    snaps = store.list_snapshots(FUND, COMPANY)
    assert [s.period for s in snaps] == ["2026-Q1", "2026-Q2"]
    assert all(is_engine_derived(s) for s in snaps)
    assert store.is_billable(COMPANY)
    assert [p["adjusted_ebitda"] for p in store.ebitda_sparkline(COMPANY)] == [
        2_200_000.0,
        2_320_000.0,
    ]
    assert store.quarter_delta(COMPANY) is not None


def test_a_manual_only_company_is_not_billable() -> None:
    store = PortfolioStore()
    store.add_company(PortfolioCompany(id="co-2", fund_id=FUND, name="Typed Ltd"))
    store.record_snapshot(
        FUND,
        "co-2",
        period="2026-Q1",
        adjusted_financials={
            "deal_id": "co-2",
            "run_id": "manual-2026-Q1",
            "status": "unverified",
            "reported": {"deal_id": "co-2", "ebitda": 1.0},
            "adjusted": {"deal_id": "co-2", "ebitda": 1.0},
            "confidence": 0.0,
        },
    )
    assert not store.is_billable("co-2")
