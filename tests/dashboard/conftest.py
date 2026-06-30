"""Shared fixtures for dashboard service tests (AGENTS_12).

Hermetic: every upstream (ingestion, agents, audit, output) is an in-memory
stub. No live containers; the dashboard aggregator runs for real so the
summary/pipeline/recent/usage composition is genuinely exercised.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fany_dashboard.clients import (
    AgentsRun,
    AuditEvent,
    DealRow,
    DocumentRef,
    EnvLicenseSource,
)
from fany_dashboard.service import DashboardService

CLIENT = "client-7"
PRINCIPAL = "analyst-1"
DEAL_A = "01J0DEAL00000000000000000A"
DEAL_B = "01J0DEAL00000000000000000B"
DEAL_C = "01J0DEAL00000000000000000C"
RUN_A = "01J0RUN00000000000000000RA"
RUN_B = "01J0RUN00000000000000000RB"


def _ts(minutes_ago: int) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat()


class StubIngestion:
    def __init__(self, deals: list[DealRow] | None = None) -> None:
        self.deals = deals or [
            DealRow(DEAL_A, CLIENT, "in_progress", _ts(120), None),
            DealRow(DEAL_B, CLIENT, "completed", _ts(600), _ts(60)),
            DealRow(DEAL_C, CLIENT, "pending", _ts(30), None),
        ]

    def list_deals(self, *, client_id: str) -> list[DealRow]:
        # client_id scoping is honoured by the stub; in production the upstream
        # filters server-side.
        _ = client_id
        return list(self.deals)

    def list_documents(self, deal_id: str) -> list[DocumentRef]:
        return [
            DocumentRef(
                ulid="01J0DOC000000000000000001",
                deal_id=deal_id,
                filename="ar.pdf",
                kind="annual_report",
                status="extracted",
            )
        ]


class StubAgents:
    def __init__(self, runs: list[AgentsRun] | None = None) -> None:
        af_a = {
            "reported": {"deal_id": DEAL_A, "ebitda": 2_500_000.0, "revenue": 10_000_000.0},
            "adjusted": {"deal_id": DEAL_A, "ebitda": 2_750_000.0, "revenue": 10_000_000.0},
            "flags": [],
        }
        af_b = {
            "reported": {"deal_id": DEAL_B, "ebitda": 3_000_000.0, "revenue": 12_000_000.0},
            "adjusted": {"deal_id": DEAL_B, "ebitda": 2_400_000.0, "revenue": 12_000_000.0},
            "flags": [{"materiality": "high"}],
        }
        self.runs = runs or [
            AgentsRun(
                run_id=RUN_A,
                deal_id=DEAL_A,
                status="completed",
                confidence=0.82,
                adjusted_financials=af_a,
                started_at=_ts(100),
                finished_at=_ts(95),
            ),
            AgentsRun(
                run_id=RUN_B,
                deal_id=DEAL_B,
                status="completed",
                confidence=0.61,
                adjusted_financials=af_b,
                started_at=_ts(70),
                finished_at=_ts(65),
            ),
        ]

    def list_runs(self) -> list[AgentsRun]:
        return list(self.runs)


class StubAudit:
    def __init__(self) -> None:
        self._events: dict[str, list[AuditEvent]] = {
            DEAL_A: [AuditEvent("01J0AEV0000000000000000A1", "rule.fired", _ts(10), DEAL_A)],
            DEAL_B: [AuditEvent("01J0AEV0000000000000000B1", "rule.fired", _ts(50), DEAL_B)],
            DEAL_C: [AuditEvent("01J0AEV0000000000000000C1", "document.ingested", _ts(25), DEAL_C)],
        }

    def events(self, *, deal_id: str, limit: int = 1) -> list[AuditEvent]:
        return list(self._events.get(deal_id, []))[:limit]


class StubOutput:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_deals: set[str] = set()

    def one_page(self, deal_id: str) -> Any:
        from fany_dashboard.clients import OutputOnePage

        self.calls.append(deal_id)
        if deal_id in self.fail_deals:
            raise RuntimeError("output unavailable")
        return OutputOnePage(
            one_page_pdf_url=f"/output/{deal_id}/one_page.pdf",
            template_version="1.0.0",
        )


class StubTeams:
    """AGENTS_17 teams stub: maps team_id -> deal ids (for pipeline filtering)."""

    def __init__(self, deals_by_team: dict[str, list[str]] | None = None) -> None:
        self.deals_by_team = deals_by_team or {
            "01HK153X0000000000000000T1": [DEAL_A, DEAL_B],
        }
        self.calls: list[str] = []

    def team_deal_ids(self, team_id: str) -> list[str]:
        self.calls.append(team_id)
        return list(self.deals_by_team.get(team_id, []))


class FailingTeams(StubTeams):
    def team_deal_ids(self, team_id: str) -> list[str]:
        raise RuntimeError("teams unavailable")


class FailingIngestion(StubIngestion):
    def list_deals(self, *, client_id: str) -> list[DealRow]:
        raise RuntimeError("ingestion unavailable")


class FailingAgents(StubAgents):
    def list_runs(self) -> list[AgentsRun]:
        raise RuntimeError("agents unavailable")


@pytest.fixture
def license_source() -> EnvLicenseSource:
    return EnvLicenseSource(tier="professional", deals_included=10)


@pytest.fixture
def ingestion() -> StubIngestion:
    return StubIngestion()


@pytest.fixture
def agents() -> StubAgents:
    return StubAgents()


@pytest.fixture
def audit() -> StubAudit:
    return StubAudit()


@pytest.fixture
def output() -> StubOutput:
    return StubOutput()


@pytest.fixture
def teams() -> StubTeams:
    return StubTeams()


@pytest.fixture
def service(
    ingestion: StubIngestion,
    agents: StubAgents,
    audit: StubAudit,
    output: StubOutput,
    teams: StubTeams,
    license_source: EnvLicenseSource,
) -> DashboardService:
    return DashboardService(
        ingestion=ingestion,
        agents=agents,
        audit=audit,
        output=output,
        teams=teams,
        license_source=license_source,
    )
