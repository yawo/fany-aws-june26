"""Typed upstream-service clients for the BFF (AGENTS_10).

Each client is a thin httpx wrapper around the AGENTS_01/02/05/07/08/09
endpoints the portal surfaces. They are injectable so tests can swap in
httpx.MockTransport; production builds them from settings/env base URLs.

Design note: the BFF never exposes the internal service base URLs to the
browser. The browser only ever sees ``/bff/*`` paths and short-lived bearer
tokens; all upstream calls carry server-side scoping headers (``X-Client-Id``,
``X-Deal-Id``) derived from the authenticated principal.
"""

from __future__ import annotations

from typing import Any, Protocol, cast

import httpx


class UpstreamClient(Protocol):
    """Minimal contract every upstream client satisfies (for typing/tests)."""

    base_url: str


def _client(base_url: str, *, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(base_url=base_url.rstrip("/"), transport=transport, timeout=30.0)


def _async_client(base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base_url.rstrip("/"), transport=transport, timeout=30.0)


class IngestionClient:
    """AGENTS_01 surface used by the portal (upload, checklist, coverage)."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def upload(
        self,
        *,
        filename: str,
        content: bytes,
        mime: str,
        client_id: str,
        deal_id: str | None,
    ) -> dict[str, Any]:
        files = {"file": (filename, content, mime)}
        headers = {"X-Client-Id": client_id}
        if deal_id:
            headers["X-Deal-Id"] = deal_id
        resp = self._client.post("/documents", files=files, headers=headers)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_documents(self, deal_id: str) -> dict[str, Any]:
        resp = self._client.get("/documents", params={"deal_id": deal_id})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_document(self, document_ulid: str) -> dict[str, Any]:
        resp = self._client.get(f"/documents/{document_ulid}")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_extraction(self, document_ulid: str) -> dict[str, Any]:
        resp = self._client.get(f"/documents/{document_ulid}/extraction")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def set_checklist(self, deal_id: str, types: list[str]) -> dict[str, Any]:
        resp = self._client.post(f"/documents/{deal_id}/checklist", json={"types": types})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def patch_checklist(self, deal_id: str, kind: str, status: str) -> dict[str, Any]:
        resp = self._client.patch(f"/documents/{deal_id}/checklist/{kind}", json={"status": status})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def coverage(self, deal_id: str) -> dict[str, Any]:
        resp = self._client.get(f"/documents/{deal_id}/coverage")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def readiness(
        self,
        deal_id: str,
        *,
        template: str | None = None,
        periods: list[str] | None = None,
    ) -> dict[str, Any]:
        """DD M6: data-room readiness report for a deal."""
        params: dict[str, Any] = {}
        if template:
            params["template"] = template
        if periods:
            params["periods"] = ",".join(periods)
        resp = self._client.get(f"/documents/{deal_id}/readiness", params=params)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def patch_document_metadata(
        self, document_ulid: str, fields: dict[str, Any], *, actor: str
    ) -> dict[str, Any]:
        """DD M6: reviewer metadata edit; actor forwarded for the audit trail."""
        resp = self._client.patch(
            f"/documents/{document_ulid}/metadata",
            json=fields,
            headers={"X-Actor-Id": actor},
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def deal_ids_for_client(self, client_id: str) -> list[str]:
        """Distinct deal ids for an org, derived from its document index.

        Resolves the auth contract's "empty deal allow-list = all the org's
        deals" into a concrete list (same derivation the dashboard service
        uses; ingestion exposes no ``GET /deals`` yet).
        """
        resp = self._client.get("/documents", headers={"X-Client-Id": client_id})
        resp.raise_for_status()
        body = resp.json()
        docs = body.get("documents", []) if isinstance(body, dict) else []
        seen: dict[str, None] = {}
        for doc in docs:
            deal_id = doc.get("deal_id") or doc.get("ulid")
            if deal_id:
                seen.setdefault(str(deal_id))
        return sorted(seen)

    def request_list(self, deal_id: str, *, language: str = "en") -> dict[str, Any]:
        """AGENTS_31: ranked document request list (items + copyable text)."""
        resp = self._client.get(
            f"/documents/{deal_id}/request-list", params={"language": language}
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def offboard(self, deal_id: str) -> dict[str, Any]:
        """AGENTS_30: purge the deal's raw documents; returns the erasure manifest."""
        resp = self._client.post(f"/deals/{deal_id}/offboard")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class GraphClient:
    """AGENTS_02 read surface (``GET /graph/query``) for the graph explorer."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def query(
        self,
        *,
        deal_id: str | None = None,
        node_type: str | None = None,
        depth: int = 1,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"depth": depth, "limit": limit, "offset": offset}
        if deal_id:
            params["deal_id"] = deal_id
        if node_type:
            params["node_type"] = node_type
        resp = self._client.get("/graph/query", params=params)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def deal_qa(self, deal_id: str, question: str) -> dict[str, Any]:
        """AGENTS_21: ask a deal-scoped question; answer carries citations."""
        resp = self._client.post(f"/deals/{deal_id}/qa", json={"question": question})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def deal_qa_history(self, deal_id: str) -> list[dict[str, Any]]:
        resp = self._client.get(f"/deals/{deal_id}/qa/history")
        resp.raise_for_status()
        return cast(list[dict[str, Any]], resp.json())

    def close(self) -> None:
        self._client.close()


class AgentsClient:
    """AGENTS_05 surface: start a run + poll status."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def start_run(self, deal_id: str, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self._client.post("/agents/run", params={"deal_id": deal_id}, json=body or {})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_run(self, run_id: str) -> dict[str, Any]:
        resp = self._client.get(f"/agents/runs/{run_id}")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_runs(self) -> dict[str, Any]:
        resp = self._client.get("/agents/runs")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def run_progress(self, deal_id: str, run_id: str) -> dict[str, Any]:
        """AGENTS_23 stage tracker: stages advanced + preliminary flags."""
        resp = self._client.get(f"/deals/{deal_id}/runs/{run_id}/progress")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_diligence(self, deal_id: str, run_id: str) -> dict[str, Any]:
        """DD M5: deal+run-scoped diligence result from the agents service."""
        resp = self._client.get(f"/deals/{deal_id}/runs/{run_id}/diligence")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def patch_finding_review(
        self, deal_id: str, run_id: str, finding_id: str, *, body: dict[str, Any]
    ) -> dict[str, Any]:
        """DD M5: apply one finding review decision (reviewer set by BFF)."""
        resp = self._client.patch(
            f"/deals/{deal_id}/runs/{run_id}/diligence/findings/{finding_id}",
            json=body,
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def deal_mode(self, deal_id: str) -> str:
        """AGENTS_24: the deal's current mode ('screening' | 'full')."""
        resp = self._client.get(f"/deals/{deal_id}/mode")
        resp.raise_for_status()
        return cast(str, resp.json().get("mode", "full"))

    def screening_conversion(self) -> dict[str, Any]:
        """AGENTS_24/25 funnel metric: screened→full conversion stats."""
        resp = self._client.get("/stats/screening-conversion")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def unit_economics(self) -> dict[str, Any]:
        """AGENTS_28: cost-per-run + gross margin per product line (the CFO stat)."""
        resp = self._client.get("/stats/unit-economics")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def usage_rollup(self, deal_ids: list[str]) -> dict[str, Any]:
        """AGENTS_29.1: runs by mode + QoQ over the given deals (renewal view)."""
        resp = self._client.get(
            "/stats/usage-rollup", params={"deal_ids": ",".join(deal_ids)}
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class RulesClient:
    """AGENTS_25 admin surface: benchmark corpus-growth metric."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def corpus_summary(self) -> dict[str, Any]:
        resp = self._client.get("/benchmarks/corpus")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def changelog(self, *, deal_ids: list[str] | None = None) -> dict[str, Any]:
        """AGENTS_29.3 client-facing rules changelog. ``deal_ids`` (the org's own
        deals, set by the BFF) attributes the fund's own contribution count."""
        params = {"deal_ids": ",".join(deal_ids)} if deal_ids else None
        resp = self._client.get("/rules/changelog", params=params)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class ModelsClient:
    """AGENTS_07 surface: DCF/LBO + Excel download."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def run_dcf(self, deal_id: str, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self._client.post("/models/dcf", params={"deal_id": deal_id}, json=body or {})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def run_lbo(self, deal_id: str, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self._client.post("/models/lbo", params={"deal_id": deal_id}, json=body or {})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def excel(self, run_id: str) -> bytes:
        resp = self._client.get(f"/models/{run_id}/excel")
        resp.raise_for_status()
        return resp.content

    def close(self) -> None:
        self._client.close()


class AuditClient:
    """AGENTS_08 surface: events, trace, feedback, export."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def events(
        self,
        *,
        deal_id: str | None = None,
        since: str | None = None,
        event_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if deal_id:
            params["deal_id"] = deal_id
        if since:
            params["since"] = since
        if event_type:
            params["event_type"] = event_type
        resp = self._client.get("/audit/events", params=params)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def trace(self, entity_ulid: str) -> dict[str, Any]:
        resp = self._client.get(f"/audit/trace/{entity_ulid}")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def evidence(self, adjustment_id: str) -> dict[str, Any]:
        """AGENTS_20: rule + version + confidence + source_refs for a number."""
        resp = self._client.get(f"/evidence/{adjustment_id}")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def evidence_page(self, document_id: str, page: int, *, adjustment_id: str | None = None) -> bytes:
        """AGENTS_20: the source page rendered as a PNG with highlights."""
        params = {"adjustment_id": adjustment_id} if adjustment_id else None
        resp = self._client.get(f"/evidence/document/{document_id}/page/{page}", params=params)
        resp.raise_for_status()
        return resp.content

    def flags_lifecycle(
        self, deal_id: str, *, status: str | None = None, assignee: str | None = None
    ) -> list[dict[str, Any]]:
        """AGENTS_22: the flag board — lifecycle states for a deal."""
        params: dict[str, Any] = {}
        if status:
            params["status"] = status
        if assignee:
            params["assignee"] = assignee
        resp = self._client.get(f"/deals/{deal_id}/flags", params=params)
        resp.raise_for_status()
        return cast(list[dict[str, Any]], resp.json())

    def set_flag_status(self, deal_id: str, flag_id: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.put(f"/deals/{deal_id}/flags/{flag_id}/status", json=body)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def append_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append one canonical AuditEvent (DD M5 review decisions)."""
        resp = self._client.post("/audit/events", json={"event": event})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def submit_feedback(self, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post("/feedback", json=body)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def export(self, deal_id: str) -> dict[str, Any]:
        resp = self._client.post("/audit/export", params={"deal_id": deal_id})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class OutputClient:
    """AGENTS_09 surface: pack + simulator spec + PDF download."""

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def build_pack(
        self,
        deal_id: str,
        *,
        organization_id: str | None = None,
        sector: str | None = None,
        size_band: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"deal_id": deal_id}
        if organization_id:
            params["organization_id"] = organization_id
        # AGENTS_25: forward THIS deal's anonymised dims so the benchmark chip
        # reflects the deal's sector, not the output service's env-var default.
        if sector:
            params["sector"] = sector
        if size_band:
            params["size_band"] = size_band
        resp = self._client.post("/output/pack", params=params)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def simulator_spec(self, deal_id: str, *, model: str = "dcf") -> dict[str, Any]:
        resp = self._client.get(f"/output/{deal_id}/simulator", params={"model": model})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def ebitda_bridge(self, deal_id: str) -> dict[str, Any]:
        """AGENTS_20: the reported→adjusted waterfall; each adjustment step
        carries its ``adjustment_id`` for evidence click-through."""
        resp = self._client.get(f"/output/ebitda-bridge/{deal_id}")
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def fetch_pdf(self, deal_id: str, kind: str) -> bytes:
        resp = self._client.get(f"/output/{deal_id}/{kind}.pdf")
        resp.raise_for_status()
        return resp.content

    def meeting_pack(
        self, deal_id: str, *, language: str = "en", organization_id: str | None = None
    ) -> bytes:
        """AGENTS_22 materiality-ranked management-meeting pack PDF."""
        params: dict[str, Any] = {"language": language}
        if organization_id:
            params["organization_id"] = organization_id
        resp = self._client.post(f"/deals/{deal_id}/meeting-pack", params=params)
        resp.raise_for_status()
        return resp.content

    def disclosure_annex(
        self,
        deal_id: str,
        body: dict[str, Any],
        *,
        language: str = "en",
        organization_id: str | None = None,
    ) -> bytes:
        """AGENTS_30: EU AI Act Art. 13 disclosure annex PDF (body from the trail)."""
        params: dict[str, Any] = {"language": language}
        if organization_id:
            params["organization_id"] = organization_id
        resp = self._client.post(
            f"/deals/{deal_id}/disclosure-annex", params=params, json=body
        )
        resp.raise_for_status()
        return resp.content

    def request_list_pdf(
        self,
        deal_id: str,
        items: list[dict[str, Any]],
        *,
        language: str = "en",
        organization_id: str | None = None,
    ) -> bytes:
        """AGENTS_31: the document request list as a letterhead PDF."""
        params: dict[str, Any] = {"language": language}
        if organization_id:
            params["organization_id"] = organization_id
        resp = self._client.post(
            f"/deals/{deal_id}/request-list", params=params, json={"items": items}
        )
        resp.raise_for_status()
        return resp.content

    def vendor_security_pack(
        self, *, language: str = "en", organization_id: str | None = None
    ) -> bytes:
        """AGENTS_30: the static CISO/DORA answers as a PDF."""
        params: dict[str, Any] = {"format": "pdf", "language": language}
        if organization_id:
            params["organization_id"] = organization_id
        resp = self._client.get("/compliance/vendor-security-pack", params=params)
        resp.raise_for_status()
        return resp.content

    def delta_memo(
        self,
        deal_id: str,
        *,
        before: dict[str, Any],
        after: dict[str, Any],
        from_version: int = 1,
        to_version: int = 2,
        language: str = "en",
        organization_id: str | None = None,
    ) -> bytes:
        """AGENTS_27: one-page quarterly delta memo PDF between two snapshots."""
        params: dict[str, Any] = {"language": language}
        if organization_id:
            params["organization_id"] = organization_id
        resp = self._client.post(
            f"/deals/{deal_id}/diff/memo",
            params=params,
            json={
                "before": before,
                "after": after,
                "from_version": from_version,
                "to_version": to_version,
            },
        )
        resp.raise_for_status()
        return resp.content

    def create_share(self, deal_id: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post(f"/deals/{deal_id}/shares", json=body)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_shares(self, deal_id: str) -> list[dict[str, Any]]:
        resp = self._client.get(f"/deals/{deal_id}/shares")
        resp.raise_for_status()
        return cast(list[dict[str, Any]], resp.json())

    def revoke_share(self, deal_id: str, share_id: str) -> None:
        resp = self._client.delete(f"/deals/{deal_id}/shares/{share_id}")
        resp.raise_for_status()

    def close(self) -> None:
        self._client.close()


__all__ = [
    "AgentsClient",
    "AuthClient",
    "AuditClient",
    "DashboardClient",
    "SettingsClient",
    "GraphClient",
    "IngestionClient",
    "ModelsClient",
    "OutputClient",
    "RulesClient",
    "UpstreamClient",
    "BrandingClient",
    "NotificationsClient",
]


class DashboardClient:
    """AGENTS_12 surface: dashboard aggregation (summary/pipeline/recent/usage).

    The BFF resolves the authenticated ``Principal`` and forwards the
    principal id + client id + deal allow-list to the dashboard service as
    server-side headers (``X-Principal-Id`` / ``X-Client-Id`` / ``X-Deal-Ids``),
    exactly as the BFF scopes ingestion/uploads. The dashboard service is
    never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def summary(
        self,
        *,
        principal_id: str,
        client_id: str,
        deal_ids: list[str] | None = None,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if team_id:
            params["team_id"] = team_id
        resp = self._client.get(
            "/dashboard/summary",
            params=params or None,
            headers=_dashboard_headers(principal_id, client_id, deal_ids),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def pipeline(
        self,
        *,
        principal_id: str,
        client_id: str,
        deal_ids: list[str] | None = None,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if team_id:
            params["team_id"] = team_id
        resp = self._client.get(
            "/dashboard/pipeline",
            params=params or None,
            headers=_dashboard_headers(principal_id, client_id, deal_ids),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def recent_analyses(
        self,
        *,
        principal_id: str,
        client_id: str,
        deal_ids: list[str] | None = None,
        limit: int = 10,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"limit": limit}
        if team_id:
            params["team_id"] = team_id
        resp = self._client.get(
            "/dashboard/recent-analyses",
            params=params,
            headers=_dashboard_headers(principal_id, client_id, deal_ids),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def usage(
        self,
        *,
        principal_id: str,
        client_id: str,
        deal_ids: list[str] | None = None,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if team_id:
            params["team_id"] = team_id
        resp = self._client.get(
            "/dashboard/usage",
            params=params or None,
            headers=_dashboard_headers(principal_id, client_id, deal_ids),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # -- portfolio monitoring (AGENTS_27) ---------------------------------
    # ``fund_id`` is the org; the BFF passes the principal's ``client_id`` so
    # the browser can never read another fund's portfolio.
    def portfolio_companies(self, *, fund_id: str) -> dict[str, Any]:
        resp = self._client.get("/portfolio/companies", params={"fund_id": fund_id})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def portfolio_billing(self, *, fund_id: str) -> dict[str, Any]:
        resp = self._client.get("/portfolio/billing", params={"fund_id": fund_id})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def register_portfolio_company(
        self, *, fund_id: str, name: str, status: str = "active"
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/portfolio/companies",
            json={"fund_id": fund_id, "name": name, "status": status},
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def record_snapshot(
        self,
        company_id: str,
        *,
        fund_id: str,
        period: str,
        adjusted_financials: dict[str, Any],
        deal_id: str | None = None,
    ) -> dict[str, Any]:
        """AGENTS_27: record a quarterly monitoring snapshot for a company.

        ``fund_id`` is enforced by the dashboard store itself (404 on a
        company outside the fund), so the boundary can't be forgotten here.
        """
        body: dict[str, Any] = {"period": period, "adjusted_financials": adjusted_financials}
        if deal_id:
            body["deal_id"] = deal_id
        resp = self._client.post(
            f"/portfolio/{company_id}/snapshot", params={"fund_id": fund_id}, json=body
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_snapshots(self, company_id: str, *, fund_id: str) -> dict[str, Any]:
        resp = self._client.get(
            f"/portfolio/{company_id}/snapshots", params={"fund_id": fund_id}
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class SettingsClient:
    """AGENTS_13 surface: per-user preferences + per-section updates.

    The BFF resolves the authenticated ``Principal`` and forwards the user
    id to the settings service as a server-side ``X-User-Id`` header, exactly
    as the BFF scopes the dashboard service via ``X-Principal-Id``. The
    settings service is never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def get(self, *, user_id: str) -> dict[str, Any]:
        resp = self._client.get("/settings", headers={"X-User-Id": user_id})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_notifications(self, *, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._put_section("notifications", user_id, body)

    def update_analysis(self, *, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._put_section("analysis", user_id, body)

    def update_exports(self, *, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._put_section("exports", user_id, body)

    def update_appearance(self, *, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._put_section("appearance", user_id, body)

    def _put_section(self, section: str, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.put(
            f"/settings/{section}",
            json=body,
            headers={"X-User-Id": user_id},
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def analysis_defaults(self, *, user_id: str) -> dict[str, Any]:
        """Fetch just the analysis_defaults section for a new analysis.

        AGENTS_13 §3.1: the portal BFF fetches the user's analysis defaults and
        applies them to ``POST /bff/agents/run`` when the caller does not
        override a field per-analysis. Returns the raw section payload.
        """
        resp = self._client.get("/settings", headers={"X-User-Id": user_id})
        resp.raise_for_status()
        prefs = cast(dict[str, Any], resp.json())
        return prefs.get("analysis_defaults") or {}

    def close(self) -> None:
        self._client.close()


def _dashboard_headers(
    principal_id: str,
    client_id: str,
    deal_ids: list[str] | None,
) -> dict[str, str]:
    headers = {"X-Principal-Id": principal_id, "X-Client-Id": client_id}
    if deal_ids is not None:
        # Sent even when empty: an empty allow-list means "no deals", and an
        # omitted header would read as "all deals" (REVIEW_OPUS_OCT M1).
        headers["X-Deal-Ids"] = ",".join(deal_ids)
    return headers


class AdminClient:
    """AGENTS_14 surface: user / org / license / feature / audit / system admin.

    The BFF resolves the authenticated ``Principal`` to an admin-scoped request
    by looking up the user's role from the admin service and forwarding it as
    server-side ``X-User-Id`` / ``X-User-Role`` headers, exactly as the BFF
    scopes the dashboard service via ``X-Principal-Id``. The admin service is
    never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def _admin_headers(self, principal_id: str, role: str) -> dict[str, str]:
        return {"X-User-Id": principal_id, "X-User-Role": role}

    def get_user_role(self, user_id: str) -> str:
        """Look up a user's role from the admin store (BFF scoping seam).

        Returns ``"analyst"`` when the user is unknown so a non-admin caller is
        rejected with 403 by the admin service (never 500). Used by the BFF to
        stamp ``X-User-Role`` before proxying to ``/admin/*``.
        """
        # The admin service does not expose a per-user role endpoint in v1; the
        # BFF uses the internal users list + filter. Hermetic store seeds an
        # admin, so the seeded admin principal resolves to "admin".
        resp = self._client.get(
            "/admin/users",
            params={"page": 1, "limit": 200},
            headers={"X-User-Id": user_id, "X-User-Role": "admin"},
        )
        if resp.status_code != 200:
            return "analyst"
        users = cast(dict[str, Any], resp.json()).get("users", [])
        for u in users:
            if u.get("id") == user_id:
                return cast(str, u.get("role", "analyst"))
        return "analyst"

    def list_users(
        self, *, principal_id: str, role: str, page: int = 1, limit: int = 50
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/users",
            params={"page": page, "limit": limit},
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def invite_user(self, *, principal_id: str, role: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post(
            "/admin/users/invite",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_user_role(
        self, *, principal_id: str, role: str, user_id: str, new_role: str
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/users/{user_id}/role",
            json={"role": new_role},
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_user_status(
        self, *, principal_id: str, role: str, user_id: str, status: str
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/users/{user_id}/status",
            json={"status": status},
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def reset_password(self, *, principal_id: str, role: str, user_id: str) -> dict[str, Any]:
        resp = self._client.post(
            f"/admin/users/{user_id}/reset-password",
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def bulk_deactivate(
        self, *, principal_id: str, role: str, user_ids: list[str]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/admin/users/bulk-deactivate",
            json={"user_ids": user_ids},
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_organizations(
        self,
        *,
        principal_id: str,
        role: str,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "limit": limit}
        if tier:
            params["tier"] = tier
        resp = self._client.get(
            "/admin/organizations",
            params=params,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_organization(
        self, *, principal_id: str, role: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/admin/organizations",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def adjust_credits(
        self, *, principal_id: str, role: str, org_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/organizations/{org_id}/credits",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_org_tier(
        self, *, principal_id: str, role: str, org_id: str, tier: str
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/organizations/{org_id}/tier",
            json={"tier": tier},
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_license_tiers(self, *, principal_id: str, role: str) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/licenses/tiers",
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_features(self, *, principal_id: str, role: str) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/features",
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_feature(
        self, *, principal_id: str, role: str, feature_id: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/features/{feature_id}",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def set_feature_override(
        self, *, principal_id: str, role: str, feature_id: str, org_id: str, enabled: bool
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/features/{feature_id}/orgs/{org_id}",
            json={"enabled": enabled},
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_audit_logs(self, *, principal_id: str, role: str, **params: Any) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/audit-logs",
            params=params,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def system_status(self, *, principal_id: str, role: str) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/system/status",
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def set_maintenance(
        self, *, principal_id: str, role: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.put(
            "/admin/system/maintenance",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_maintenance(self, *, principal_id: str, role: str) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/system/maintenance",
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def llm_providers(self, *, principal_id: str, role: str) -> dict[str, Any]:
        resp = self._client.get(
            "/admin/system/llm-providers",
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class TeamsClient:
    """AGENTS_17 surface: teams, members, deals, permissions.

    The BFF resolves the authenticated ``Principal`` and forwards the user id +
    role + org to the teams service as server-side ``X-User-Id`` /
    ``X-User-Role`` / ``X-User-Org`` headers (the same scoping seam the admin
    + billing services use, AGENTS_14/16 §3). The teams service is never
    exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def _headers(self, principal_id: str, role: str, org_id: str | None) -> dict[str, str]:
        headers = {"X-User-Id": principal_id, "X-User-Role": role}
        if org_id:
            headers["X-User-Org"] = org_id
        return headers

    def list_teams(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.get(
            "/teams",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_team(
        self, *, principal_id: str, role: str, org_id: str | None, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/teams",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_team(
        self, *, principal_id: str, role: str, org_id: str | None, team_id: str
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/teams/{team_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_team(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        team_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/teams/{team_id}",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_team(
        self, *, principal_id: str, role: str, org_id: str | None, team_id: str
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/teams/{team_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- members --------------------------------------------------------

    def list_members(
        self, *, principal_id: str, role: str, org_id: str | None, team_id: str
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/teams/{team_id}/members",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def add_member(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        team_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/teams/{team_id}/members",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_member_role(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        team_id: str,
        user_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/teams/{team_id}/members/{user_id}",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def remove_member(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        team_id: str,
        user_id: str,
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/teams/{team_id}/members/{user_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_available_members(
        self, *, principal_id: str, role: str, org_id: str | None, team_id: str
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/teams/{team_id}/members/available",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- deals ----------------------------------------------------------

    def list_team_deals(
        self, *, principal_id: str, role: str, org_id: str | None, team_id: str
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/teams/{team_id}/deals",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def assign_deals(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        team_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/teams/{team_id}/deals",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def unassign_deal(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        team_id: str,
        deal_id: str,
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/teams/{team_id}/deals/{deal_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class BillingClient:
    """AGENTS_16 surface: subscription, checkout, portal, history, admin.

    The BFF resolves the authenticated ``Principal`` and forwards the user id +
    role + org to the billing service as server-side ``X-User-Id`` /
    ``X-User-Role`` / ``X-User-Org`` headers (the same scoping seam the admin
    service uses, AGENTS_14 §3). The billing service is never exposed to the
    browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def _headers(self, principal_id: str, role: str, org_id: str | None) -> dict[str, str]:
        headers = {"X-User-Id": principal_id, "X-User-Role": role}
        if org_id:
            headers["X-User-Org"] = org_id
        return headers

    def get_subscription(
        self, *, principal_id: str, role: str, org_id: str | None
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/billing/subscription",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_checkout(
        self, *, principal_id: str, role: str, org_id: str | None, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/billing/checkout",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_portal(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.post(
            "/billing/portal",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_history(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.get(
            "/billing/history",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- admin --------------------------------------------------------

    def _admin_headers(self, principal_id: str, role: str) -> dict[str, str]:
        return {"X-User-Id": principal_id, "X-User-Role": role}

    def list_accounts(
        self,
        *,
        principal_id: str,
        role: str,
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "limit": limit}
        if tier:
            params["tier"] = tier
        resp = self._client.get(
            "/admin/billing/accounts",
            params=params,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_tier(
        self, *, principal_id: str, role: str, tier_name: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/admin/billing/tiers/{tier_name}",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def refund(self, *, principal_id: str, role: str, body: dict[str, Any]) -> dict[str, Any]:
        resp = self._client.post(
            "/admin/billing/refund",
            json=body,
            headers=self._admin_headers(principal_id, role),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class IntegrationsClient:
    """AGENTS_18 surface: webhooks, data rooms, api keys.

    The BFF resolves the authenticated ``Principal`` and forwards the user id +
    role + org to the integrations service as server-side ``X-User-Id`` /
    ``X-User-Role`` / ``X-User-Org`` headers (the same scoping seam the admin
    + billing + teams services use, AGENTS_14/16/17 §3). The integrations
    service is never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def _headers(self, principal_id: str, role: str, org_id: str | None) -> dict[str, str]:
        headers = {"X-User-Id": principal_id, "X-User-Role": role}
        if org_id:
            headers["X-User-Org"] = org_id
        return headers

    # --- webhooks -------------------------------------------------------

    def list_webhooks(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.get(
            "/settings/webhooks",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_webhook(
        self, *, principal_id: str, role: str, org_id: str | None, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/settings/webhooks",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_webhook(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        webhook_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/settings/webhooks/{webhook_id}",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_webhook(
        self, *, principal_id: str, role: str, org_id: str | None, webhook_id: str
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/settings/webhooks/{webhook_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_webhook_deliveries(
        self, *, principal_id: str, role: str, org_id: str | None, webhook_id: str
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/settings/webhooks/{webhook_id}/deliveries",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def test_webhook(
        self, *, principal_id: str, role: str, org_id: str | None, webhook_id: str
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/settings/webhooks/{webhook_id}/test",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- data rooms -----------------------------------------------------

    def list_data_rooms(
        self, *, principal_id: str, role: str, org_id: str | None
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/settings/data-rooms",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_data_room(
        self, *, principal_id: str, role: str, org_id: str | None, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/settings/data-rooms",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_data_room(
        self, *, principal_id: str, role: str, org_id: str | None, connection_id: str
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/settings/data-rooms/{connection_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_data_room(
        self, *, principal_id: str, role: str, org_id: str | None, connection_id: str
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/settings/data-rooms/{connection_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def sync_data_room(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        connection_id: str,
        folder: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if folder:
            params["folder"] = folder
        resp = self._client.post(
            f"/settings/data-rooms/{connection_id}/sync",
            params=params,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def list_data_room_documents(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        connection_id: str,
        synced: bool | None = None,
        folder: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if synced is not None:
            params["synced"] = "true" if synced else "false"
        if folder:
            params["folder"] = folder
        resp = self._client.get(
            f"/settings/data-rooms/{connection_id}/documents",
            params=params,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def import_data_room_documents(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        connection_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/settings/data-rooms/{connection_id}/documents/import",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- api keys -------------------------------------------------------

    def list_api_keys(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.get(
            "/settings/api-keys",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_api_key(
        self, *, principal_id: str, role: str, org_id: str | None, body: dict[str, Any]
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/settings/api-keys",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_api_key(
        self, *, principal_id: str, role: str, org_id: str | None, api_key_id: str
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/settings/api-keys/{api_key_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_api_key_usage(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        api_key_id: str,
        from_ts: str | None = None,
        to_ts: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if from_ts:
            params["from"] = from_ts
        if to_ts:
            params["to"] = to_ts
        resp = self._client.get(
            f"/settings/api-keys/{api_key_id}/usage",
            params=params,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class BrandingClient:
    """AGENTS_19 surface: brand config, custom domains, email templates.

    The BFF resolves the authenticated ``Principal`` and forwards the user id +
    role + org to the branding service as server-side ``X-User-Id`` /
    ``X-User-Role`` / ``X-User-Org`` headers (the same scoping seam the admin
    + billing + teams + integrations services use, AGENTS_14/16/17/18 §3). The
    branding service is never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def _headers(self, principal_id: str, role: str, org_id: str | None) -> dict[str, str]:
        headers = {"X-User-Id": principal_id, "X-User-Role": role}
        if org_id:
            headers["X-User-Org"] = org_id
        return headers

    # --- brand configuration -------------------------------------------

    def get_branding(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.get(
            "/settings/branding",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_branding(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.put(
            "/settings/branding",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def upload_logo(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        asset_kind: str,
        filename: str,
        content_type: str,
        data: bytes,
    ) -> dict[str, Any]:
        files = {"file": (filename, data, content_type)}
        resp = self._client.post(
            f"/settings/branding/{asset_kind}",
            files=files,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_logo(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        asset_kind: str,
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/settings/branding/{asset_kind}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- custom domains -------------------------------------------------

    def list_domains(self, *, principal_id: str, role: str, org_id: str | None) -> dict[str, Any]:
        resp = self._client.get(
            "/settings/domains",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def create_domain(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/settings/domains",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def verify_domain(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        domain_id: str,
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/settings/domains/{domain_id}/verify",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_domain(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        domain_id: str,
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/settings/domains/{domain_id}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def tls_status(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        domain_id: str,
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/settings/domains/{domain_id}/tls-status",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    # --- email templates ------------------------------------------------

    def list_email_templates(
        self, *, principal_id: str, role: str, org_id: str | None
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/settings/email-templates",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_email_template(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        template_type: str,
    ) -> dict[str, Any]:
        resp = self._client.get(
            f"/settings/email-templates/{template_type}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_email_template(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        template_type: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.put(
            f"/settings/email-templates/{template_type}",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def delete_email_template(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        template_type: str,
    ) -> dict[str, Any]:
        resp = self._client.delete(
            f"/settings/email-templates/{template_type}",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def preview_email_template(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        template_type: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/settings/email-templates/{template_type}/preview",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class NotificationsClient:
    """PLAN_ADDITION_1 §15 surface: notification inbox + preferences.

    The BFF resolves the authenticated ``Principal`` and forwards the user id +
    role + org to the notifications service as server-side ``X-User-Id`` /
    ``X-User-Role`` / ``X-User-Org`` headers (the same scoping seam the admin
    + billing + teams + branding services use, AGENTS_14/16/17/19 §3). The
    notifications service is never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def _headers(self, principal_id: str, role: str, org_id: str | None) -> dict[str, str]:
        headers = {"X-User-Id": principal_id, "X-User-Role": role}
        if org_id:
            headers["X-User-Org"] = org_id
        return headers

    def list_notifications(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        page: int = 1,
        limit: int = 20,
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/notifications",
            params={"page": page, "limit": limit},
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def unread_count(
        self, *, principal_id: str, role: str, org_id: str | None
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/notifications/unread-count",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def mark_read(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        notification_id: str,
    ) -> dict[str, Any]:
        resp = self._client.post(
            f"/notifications/{notification_id}/read",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def mark_all_read(
        self, *, principal_id: str, role: str, org_id: str | None
    ) -> dict[str, Any]:
        resp = self._client.post(
            "/notifications/read-all",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def get_preferences(
        self, *, principal_id: str, role: str, org_id: str | None
    ) -> dict[str, Any]:
        resp = self._client.get(
            "/notifications/preferences",
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def update_preferences(
        self,
        *,
        principal_id: str,
        role: str,
        org_id: str | None,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        resp = self._client.put(
            "/notifications/preferences",
            json=body,
            headers=self._headers(principal_id, role, org_id),
        )
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()


class AuthClient:
    """AGENTS_15 surface the BFF proxies for real login (P1-1/P1-2).

    The browser posts credentials to ``/bff/auth/*``; the BFF forwards them to
    the auth service and derives the BFF principal from the *authoritative*
    login response (never from self-asserted body fields). The auth service is
    never exposed to the browser.
    """

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = _client(base_url, transport=transport)

    def login(self, *, email: str, password: str) -> dict[str, Any]:
        resp = self._client.post("/auth/login", json={"email": email, "password": password})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def refresh(self, *, refresh_token: str) -> dict[str, Any]:
        resp = self._client.post("/auth/refresh", json={"refresh_token": refresh_token})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def google_authorize_location(self, *, state: str | None = None) -> str:
        """Return the Google consent URL the browser should be redirected to.

        The auth service owns the redirect (it knows the client id + redirect
        uri); the BFF just relays its 302 ``Location`` so the browser never
        touches the internal auth origin.
        """
        params = {"state": state} if state else None
        resp = self._client.get("/auth/google", params=params)
        # The auth service answers 302 → Google (follow_redirects is off).
        loc = resp.headers.get("location")
        if not loc:
            resp.raise_for_status()
            raise httpx.HTTPError("auth service did not return a Google redirect")
        return str(loc)

    def google_callback(self, *, code: str, state: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"code": code}
        if state:
            params["state"] = state
        resp = self._client.get("/auth/google/callback", params=params)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def close(self) -> None:
        self._client.close()
