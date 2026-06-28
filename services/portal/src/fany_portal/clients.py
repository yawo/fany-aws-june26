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

    def build_pack(self, deal_id: str) -> dict[str, Any]:
        resp = self._client.post("/output/pack", params={"deal_id": deal_id})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def simulator_spec(self, deal_id: str, *, model: str = "dcf") -> dict[str, Any]:
        resp = self._client.get(f"/output/{deal_id}/simulator", params={"model": model})
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def fetch_pdf(self, deal_id: str, kind: str) -> bytes:
        resp = self._client.get(f"/output/{deal_id}/{kind}.pdf")
        resp.raise_for_status()
        return resp.content

    def close(self) -> None:
        self._client.close()


__all__ = [
    "AgentsClient",
    "AuditClient",
    "GraphClient",
    "IngestionClient",
    "ModelsClient",
    "OutputClient",
    "UpstreamClient",
]
