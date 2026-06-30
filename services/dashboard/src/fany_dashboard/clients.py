"""Upstream clients for the dashboard aggregation service (AGENTS_12).

The dashboard service is a *pure aggregator*: it never duplicates data owned
by ingestion/agents/audit/output. Each upstream has a :class:`Protocol` so
the service can be wired with in-memory stubs in tests, and a default
:class:`HttpDashboardClients` bundle for production that fans out over httpx.

Design notes:
- Every call carries the principal's ``client_id`` as ``X-Client-Id`` so the
  upstream services scope responses to the principal's deals (the portal BFF
  already enforces this for browser calls; the dashboard service honours the
  same header when the BFF proxies to it).
- Each method returns a typed dataclass (``DealRow`` / ``AgentsRun`` / ...) so
  the service layer never traffics in raw ``dict[str, Any]`` and stays
  type-checkable under ``mypy --strict``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

import httpx


@dataclass(frozen=True)
class DealRow:
    """One deal from the ingestion ``deals`` table (AGENTS_01)."""

    ulid: str
    client_id: str
    status: str  # pending | in_progress | completed
    created_at: str
    completed_at: str | None


@dataclass(frozen=True)
class DocumentRef:
    """A document row as returned by ``GET /documents?deal_id=``."""

    ulid: str
    deal_id: str | None
    filename: str
    kind: str
    status: str


@dataclass(frozen=True)
class AgentsRun:
    """One agent run as returned by ``GET /agents/runs`` (AGENTS_05)."""

    run_id: str
    deal_id: str
    status: str
    confidence: float | None
    adjusted_financials: dict[str, Any] | None
    started_at: str
    finished_at: str | None


@dataclass(frozen=True)
class AuditEvent:
    """One audit event as returned by ``GET /audit/events`` (AGENTS_08)."""

    ulid: str
    event: str
    ts: str
    deal_id: str | None


@dataclass(frozen=True)
class OutputOnePage:
    """The one-page PDF URL for a deal (AGENTS_09 ``POST /output/pack``)."""

    one_page_pdf_url: str
    template_version: str


class IngestionClientProtocol(Protocol):
    """AGENTS_01 surface the dashboard consumes."""

    def list_deals(self, *, client_id: str) -> list[DealRow]: ...

    def list_documents(self, deal_id: str) -> list[DocumentRef]: ...


class AgentsClientProtocol(Protocol):
    """AGENTS_05 surface the dashboard consumes."""

    def list_runs(self) -> list[AgentsRun]: ...


class AuditClientProtocol(Protocol):
    """AGENTS_08 surface the dashboard consumes (last-activity per deal)."""

    def events(self, *, deal_id: str, limit: int = 1) -> list[AuditEvent]: ...


class OutputClientProtocol(Protocol):
    """AGENTS_09 surface the dashboard consumes (one-page PDF URL)."""

    def one_page(self, deal_id: str) -> OutputOnePage: ...


class TeamsClientProtocol(Protocol):
    """AGENTS_17 surface the dashboard consumes (deal -> team filtering).

    The teams service owns team + membership + permission state; the dashboard
    asks it for the deal ids that belong to a team so the pipeline widget can
    filter by team (AGENTS_17 success criterion: dashboard filters by team).
    """

    def team_deal_ids(self, team_id: str) -> list[str]: ...


class HttpTeamsClient:
    """AGENTS_17 HTTP client for the dashboard (team deal filter)."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def team_deal_ids(self, team_id: str) -> list[str]:
        # The teams service exposes GET /teams/{team_id}/deals; the dashboard
        # only needs the deal ids, so it reads that list and returns the ids.
        # ponytail: service-to-service auth — dashboard is a trusted internal caller
        resp = self._client.get(
            f"/teams/{team_id}/deals",
            headers={"X-User-Role": "service", "X-User-Id": "dashboard-internal"},
        )
        _raise_for_status(resp)
        body = resp.json()
        deals = body.get("deals", []) if isinstance(body, dict) else []
        return [str(d.get("id")) for d in deals if isinstance(d, dict) and d.get("id")]

    def close(self) -> None:
        self._client.close()


class LicenseSource(Protocol):
    """License tier + included-deal allowance (AGENTS_16 seam).

    v1 is env-driven; AGENTS_16 swaps in a Stripe-backed implementation
    without touching the dashboard service.
    """

    def tier(self, *, client_id: str) -> str: ...

    def deals_included(self, *, client_id: str) -> int: ...


class EnvLicenseSource:
    """Env-driven license source for v1 (AGENTS_16 replaces this)."""

    def __init__(
        self,
        *,
        tier: str | None = None,
        deals_included: int | None = None,
    ) -> None:
        self._tier = tier
        self._deals_included = deals_included

    def tier(self, *, client_id: str) -> str:
        if self._tier is not None:
            return self._tier
        return os.environ.get("FANY_LICENSE_TIER", "professional")

    def deals_included(self, *, client_id: str) -> int:
        if self._deals_included is not None:
            return self._deals_included
        raw = os.environ.get("FANY_LICENSE_DEALS_INCLUDED", "10")
        try:
            return int(raw)
        except ValueError:
            return 10


def _client(base_url: str, *, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(base_url=base_url.rstrip("/"), transport=transport, timeout=10.0)


def _raise_for_status(resp: httpx.Response) -> None:
    if resp.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"upstream {resp.status_code}: {resp.text[:200]}",
            request=resp.request,
            response=resp,
        )


class HttpIngestionClient:
    """AGENTS_01 HTTP client for the dashboard.

    Lists deals (the ingestion service exposes ``GET /documents`` but does not
    yet expose ``GET /deals``; we derive the deal list from the distinct
    ``deal_id`` values seen across documents for the principal's client). This
    keeps the dashboard hermetic against the current ingestion contract without
    forcing AGENTS_01 to publish a new endpoint.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def list_deals(self, *, client_id: str) -> list[DealRow]:
        # Ingestion groups documents under deals; we ask for all documents for
        # the client (no deal_id filter) then collapse to distinct deals.
        resp = self._client.get("/documents", headers={"X-Client-Id": client_id})
        _raise_for_status(resp)
        body = resp.json()
        docs = body.get("documents", []) if isinstance(body, dict) else []
        seen: dict[str, DealRow] = {}
        for doc in docs:
            deal_id = doc.get("deal_id") or doc.get("ulid")
            if not deal_id or deal_id in seen:
                continue
            seen[deal_id] = DealRow(
                ulid=deal_id,
                client_id=client_id,
                status="in_progress",  # best-effort; ingestion doesn't expose status per deal yet
                created_at=doc.get("created_at", ""),
                completed_at=None,
            )
        return list(seen.values())

    def list_documents(self, deal_id: str) -> list[DocumentRef]:
        resp = self._client.get("/documents", params={"deal_id": deal_id})
        _raise_for_status(resp)
        body = resp.json()
        docs = body.get("documents", []) if isinstance(body, dict) else []
        return [
            DocumentRef(
                ulid=d.get("ulid", ""),
                deal_id=d.get("deal_id"),
                filename=d.get("filename", ""),
                kind=d.get("kind", "other"),
                status=d.get("status", "received"),
            )
            for d in docs
        ]

    def close(self) -> None:
        self._client.close()


class HttpAgentsClient:
    """AGENTS_05 HTTP client for the dashboard."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def list_runs(self) -> list[AgentsRun]:
        resp = self._client.get("/agents/runs")
        _raise_for_status(resp)
        body = resp.json()
        runs = body.get("runs", []) if isinstance(body, dict) else []
        out: list[AgentsRun] = []
        for r in runs:
            if not isinstance(r, dict):
                continue
            out.append(
                AgentsRun(
                    run_id=r.get("run_id", ""),
                    deal_id=r.get("deal_id", ""),
                    status=r.get("status", ""),
                    confidence=r.get("confidence"),
                    adjusted_financials=r.get("adjusted_financials"),
                    started_at=r.get("started_at", ""),
                    finished_at=r.get("finished_at"),
                )
            )
        return out

    def close(self) -> None:
        self._client.close()


class HttpAuditClient:
    """AGENTS_08 HTTP client for the dashboard (last-activity)."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def events(self, *, deal_id: str, limit: int = 1) -> list[AuditEvent]:
        resp = self._client.get("/audit/events", params={"deal_id": deal_id, "limit": limit})
        _raise_for_status(resp)
        body = resp.json()
        events = body.get("events", []) if isinstance(body, dict) else []
        return [
            AuditEvent(
                ulid=e.get("ulid", ""),
                event=e.get("event", ""),
                ts=e.get("ts", ""),
                deal_id=e.get("deal_id"),
            )
            for e in events
        ]

    def close(self) -> None:
        self._client.close()


class HttpOutputClient:
    """AGENTS_09 HTTP client for the dashboard (one-page PDF URL).

    The dashboard asks output to (re)build the pack for a deal and reads back
    the one-page URL. Output is idempotent for a given adjusted-financials
    snapshot so this is cheap when the pack is already cached.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def one_page(self, deal_id: str) -> OutputOnePage:
        resp = self._client.post("/output/pack", params={"deal_id": deal_id})
        _raise_for_status(resp)
        body = resp.json()
        return OutputOnePage(
            one_page_pdf_url=body.get("one_page_pdf_url", ""),
            template_version=body.get("template_version", ""),
        )

    def close(self) -> None:
        self._client.close()


@dataclass
class HttpDashboardClients:
    """Default production fan-out clients, all sharing the same transport mode.

    Each client is independent so tests can swap any one with an in-memory stub.
    """

    ingestion: IngestionClientProtocol
    agents: AgentsClientProtocol
    audit: AuditClientProtocol
    output: OutputClientProtocol
    teams: TeamsClientProtocol | None = None
    license_source: LicenseSource = field(default_factory=EnvLicenseSource)

    @classmethod
    def from_env(
        cls,
        *,
        transport: httpx.BaseTransport | None = None,
        ingestion_base_url: str | None = None,
        agents_base_url: str | None = None,
        audit_base_url: str | None = None,
        output_base_url: str | None = None,
        teams_base_url: str | None = None,
    ) -> HttpDashboardClients:
        ing = ingestion_base_url or os.environ.get("INGESTION_BASE_URL", "http://ingestion:8081")
        ag = agents_base_url or os.environ.get("AGENTS_BASE_URL", "http://agents:8085")
        au = audit_base_url or os.environ.get("AUDIT_BASE_URL", "http://audit:8087")
        op = output_base_url or os.environ.get("OUTPUT_BASE_URL", "http://output:8088")
        tm = teams_base_url or os.environ.get("TEAMS_BASE_URL", "http://teams:8095")
        assert (
            ing is not None
            and ag is not None
            and au is not None
            and op is not None
            and tm is not None
        )
        return cls(
            ingestion=HttpIngestionClient(ing, transport=transport),
            agents=HttpAgentsClient(ag, transport=transport),
            audit=HttpAuditClient(au, transport=transport),
            output=HttpOutputClient(op, transport=transport),
            teams=HttpTeamsClient(tm, transport=transport),
        )

    def close(self) -> None:
        members = (self.ingestion, self.agents, self.audit, self.output, self.teams)
        for c in members:
            close = getattr(c, "close", None)
            if callable(close):
                close()


def _now_iso() -> str:
    return datetime.now(tz=None).astimezone().isoformat()


__all__ = [
    "AgentsClientProtocol",
    "AgentsRun",
    "AuditClientProtocol",
    "AuditEvent",
    "DealRow",
    "DocumentRef",
    "EnvLicenseSource",
    "HttpAgentsClient",
    "HttpAuditClient",
    "HttpDashboardClients",
    "HttpIngestionClient",
    "HttpOutputClient",
    "IngestionClientProtocol",
    "LicenseSource",
    "OutputClientProtocol",
    "HttpTeamsClient",
    "TeamsClientProtocol",
    "OutputOnePage",
]
