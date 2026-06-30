"""Datasite data room provider (AGENTS_18 §2.5).

Hermetic by default: when no ``access_token`` is supplied the provider returns
deterministic fixtures so the service + tests exercise the full sync contract
without a live Datasite account (mirrors the AGENTS_16 mock Stripe + AGENTS_08
mock Presidio). The live client is constructed lazily so the service boots
without httpx configured.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from fany_integrations.providers.base import DataRoomDocument, DataRoomProvider

log = logging.getLogger("fany_integrations.providers.datasite")


def _mock_documents() -> list[DataRoomDocument]:
    return [
        DataRoomDocument(
            external_id="ds-001",
            name="Annual Report 2024.pdf",
            path="/Financials/Annual",
            size_bytes=1_048_576,
            mime_type="application/pdf",
            last_modified_at="2024-12-31T00:00:00Z",
            download_url=None,
        ),
        DataRoomDocument(
            external_id="ds-002",
            name="Interim Q3.xlsx",
            path="/Financials/Interim",
            size_bytes=524_288,
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            last_modified_at="2024-09-30T00:00:00Z",
            download_url=None,
        ),
        DataRoomDocument(
            external_id="ds-003",
            name="Management Letter.docx",
            path="/Audit",
            size_bytes=262_144,
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            last_modified_at="2024-11-15T00:00:00Z",
            download_url=None,
        ),
    ]


class DatasiteProvider(DataRoomProvider):
    """Datasite connector (AGENTS_18 §2.5).

    Token-based (``access_token`` in credentials). OAuth flow is not supported
    for Datasite in v1 (``get_authorization_url`` returns ``None``).
    """

    provider_id = "datasite"
    BASE_URL = "https://api.datasite.com/v1"

    def __init__(self, credentials: dict[str, Any]) -> None:
        self.access_token = credentials.get("access_token")
        self._client: Any = None
        # Hermetic by default: the provider returns deterministic fixtures
        # unless a live mode is explicitly enabled via env (mirrors AGENTS_16
        # mock Stripe + AGENTS_08 mock Presidio). A supplied access_token is
        # stored for the live client but does not by itself select live mode
        # so dev credentials never trigger real API calls.
        self._mock = os.environ.get("FANY_DATAROOM_LIVE", "") != "1"

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        import httpx

        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={"Authorization": f"Bearer {self.access_token}"},
            timeout=30.0,
        )
        return self._client

    async def authenticate(self, credentials: dict[str, Any]) -> bool:
        if self._mock:
            return True
        try:
            client = self._ensure_client()
            response = await client.get("/auth/verify")
            return bool(response.status_code == 200)
        except Exception as exc:
            log.warning("datasite auth failed: %s", exc)
            return False

    async def list_documents(
        self,
        folder_path: str | None = None,
        recursive: bool = True,
    ) -> list[DataRoomDocument]:
        if self._mock:
            docs = _mock_documents()
        else:
            client = self._ensure_client()
            params: dict[str, Any] = {"recursive": recursive}
            if folder_path:
                params["path"] = folder_path
            response = await client.get("/documents", params=params)
            response.raise_for_status()
            payload = response.json()
            docs = [
                DataRoomDocument(
                    external_id=doc["id"],
                    name=doc["name"],
                    path=doc.get("path"),
                    size_bytes=doc.get("size"),
                    mime_type=doc.get("mimeType"),
                    last_modified_at=doc.get("modifiedAt"),
                    download_url=doc.get("downloadUrl"),
                )
                for doc in payload.get("documents", [])
            ]
        if folder_path:
            docs = [d for d in docs if (d.path or "").startswith(folder_path)]
        return docs

    async def download_document(self, external_id: str) -> bytes:
        if self._mock:
            return f"datasite mock content for {external_id}".encode()
        client = self._ensure_client()
        response = await client.get(f"/documents/{external_id}/content")
        response.raise_for_status()
        return bytes(response.content)


__all__ = ["DatasiteProvider"]
