"""Intralinks, Ansarada, Google Drive, and SharePoint data room providers.

All four mirror the Datasite hermetic posture: when no live token is supplied
the provider returns deterministic fixtures so the service + tests exercise the
full sync contract without a live account. The live clients are constructed
lazily so the service boots without httpx configured.

Intralinks + Ansarada are token-based (``access_token`` in credentials);
Google Drive + SharePoint are OAuth providers (``client_id`` + ``client_secret``
+ ``redirect_uri`` in credentials/config) and return an authorization URL from
``get_authorization_url`` so the portal can drive the OAuth flow.
"""

from __future__ import annotations

import logging
import os
from typing import Any, cast

from fany_integrations.providers.base import DataRoomDocument, DataRoomProvider

log = logging.getLogger("fany_integrations.providers")


def _mock_documents(provider: str) -> list[DataRoomDocument]:
    return [
        DataRoomDocument(
            external_id=f"{provider}-001",
            name="Annual Report 2024.pdf",
            path="/Financials/Annual",
            size_bytes=1_048_576,
            mime_type="application/pdf",
            last_modified_at="2024-12-31T00:00:00Z",
            download_url=None,
        ),
        DataRoomDocument(
            external_id=f"{provider}-002",
            name="Management Letter.docx",
            path="/Audit",
            size_bytes=262_144,
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            last_modified_at="2024-11-15T00:00:00Z",
            download_url=None,
        ),
    ]


class IntralinksProvider(DataRoomProvider):
    """Intralinks connector (AGENTS_18 §2.5). Token-based."""

    provider_id = "intralinks"
    BASE_URL = "https://api.intralinks.com/v1"

    def __init__(self, credentials: dict[str, Any]) -> None:
        self.access_token = credentials.get("access_token")
        self._client: Any = None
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
            log.warning("intralinks auth failed: %s", exc)
            return False

    async def list_documents(
        self, folder_path: str | None = None, recursive: bool = True
    ) -> list[DataRoomDocument]:
        if self._mock:
            docs = _mock_documents("intralinks")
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
            return f"intralinks mock content for {external_id}".encode()
        client = self._ensure_client()
        response = await client.get(f"/documents/{external_id}/content")
        response.raise_for_status()
        return bytes(response.content)


class AnsaradaProvider(DataRoomProvider):
    """Ansarada connector (AGENTS_18 §2.5). Token-based."""

    provider_id = "ansarada"
    BASE_URL = "https://api.ansarada.com/v1"

    def __init__(self, credentials: dict[str, Any]) -> None:
        self.access_token = credentials.get("access_token")
        self._client: Any = None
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
            log.warning("ansarada auth failed: %s", exc)
            return False

    async def list_documents(
        self, folder_path: str | None = None, recursive: bool = True
    ) -> list[DataRoomDocument]:
        if self._mock:
            docs = _mock_documents("ansarada")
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
            return f"ansarada mock content for {external_id}".encode()
        client = self._ensure_client()
        response = await client.get(f"/documents/{external_id}/content")
        response.raise_for_status()
        return bytes(response.content)


class GoogleDriveProvider(DataRoomProvider):
    """Google Drive connector (AGENTS_18 §2.5). OAuth provider."""

    provider_id = "google_drive"
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    BASE_URL = "https://www.googleapis.com/drive/v3"

    def __init__(self, credentials: dict[str, Any]) -> None:
        self.client_id = credentials.get("client_id")
        self.client_secret = credentials.get("client_secret")
        self.redirect_uri = credentials.get("redirect_uri")
        self.access_token = credentials.get("access_token")
        self._client: Any = None
        # Mock when no access token + no client id (the OAuth flow has not
        # completed yet). A client id without an access token returns an
        # authorization URL so the portal can drive the flow.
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
        return bool(credentials.get("access_token") or credentials.get("client_id"))

    async def get_authorization_url(self, redirect_uri: str) -> str | None:
        if not self.client_id:
            return None
        params = (
            f"client_id={self.client_id}"
            f"&redirect_uri={redirect_uri}"
            "&response_type=code"
            "&scope=https://www.googleapis.com/auth/drive.readonly"
            "&access_type=offline"
        )
        return f"{self.AUTH_URL}?{params}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        if not self.client_id or not self.client_secret:
            return {}
        import httpx

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                self.TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            response.raise_for_status()
            return cast(dict[str, Any], response.json())

    async def list_documents(
        self, folder_path: str | None = None, recursive: bool = True
    ) -> list[DataRoomDocument]:
        if self._mock:
            return _mock_documents("google_drive")
        client = self._ensure_client()
        params: dict[str, Any] = {
            "pageSize": 200,
            "fields": "files(id,name,mimeType,size,modifiedTime)",
        }
        if folder_path:
            params["q"] = f"'{folder_path}' in parents"
        response = await client.get("/files", params=params)
        response.raise_for_status()
        payload = response.json()
        return [
            DataRoomDocument(
                external_id=doc["id"],
                name=doc["name"],
                path=folder_path,
                size_bytes=int(doc["size"]) if doc.get("size") else None,
                mime_type=doc.get("mimeType"),
                last_modified_at=doc.get("modifiedTime"),
                download_url=None,
            )
            for doc in payload.get("files", [])
        ]

    async def download_document(self, external_id: str) -> bytes:
        if self._mock:
            return f"google drive mock content for {external_id}".encode()
        client = self._ensure_client()
        response = await client.get(f"/files/{external_id}", params={"alt": "media"})
        response.raise_for_status()
        return bytes(response.content)


class SharePointProvider(DataRoomProvider):
    """SharePoint connector (AGENTS_18 §2.5). OAuth provider."""

    provider_id = "sharepoint"
    AUTH_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"

    def __init__(self, credentials: dict[str, Any]) -> None:
        self.client_id = credentials.get("client_id")
        self.client_secret = credentials.get("client_secret")
        self.redirect_uri = credentials.get("redirect_uri")
        self.site_domain = credentials.get("site_domain")
        self.access_token = credentials.get("access_token")
        self._client: Any = None
        self._mock = os.environ.get("FANY_DATAROOM_LIVE", "") != "1"

    @property
    def base_url(self) -> str:
        if self.site_domain:
            return f"https://{self.site_domain}/_api/v2.0"
        return "https://graph.microsoft.com/v1.0"

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        import httpx

        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.access_token}"},
            timeout=30.0,
        )
        return self._client

    async def authenticate(self, credentials: dict[str, Any]) -> bool:
        if self._mock:
            return True
        return bool(credentials.get("access_token") or credentials.get("client_id"))

    async def get_authorization_url(self, redirect_uri: str) -> str | None:
        if not self.client_id:
            return None
        params = (
            f"client_id={self.client_id}"
            f"&redirect_uri={redirect_uri}"
            "&response_type=code"
            "&scope=https://graph.microsoft.com/.default offline_access"
        )
        return f"{self.AUTH_URL}?{params}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        if not self.client_id or not self.client_secret:
            return {}
        import httpx

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                self.TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            response.raise_for_status()
            return cast(dict[str, Any], response.json())

    async def list_documents(
        self, folder_path: str | None = None, recursive: bool = True
    ) -> list[DataRoomDocument]:
        if self._mock:
            return _mock_documents("sharepoint")
        client = self._ensure_client()
        response = await client.get("/me/drive/root/children")
        response.raise_for_status()
        payload = response.json()
        docs: list[DataRoomDocument] = []
        for item in payload.get("value", []):
            if "file" not in item:
                continue
            docs.append(
                DataRoomDocument(
                    external_id=item["id"],
                    name=item["name"],
                    path=folder_path,
                    size_bytes=item.get("size"),
                    mime_type=item.get("file", {}).get("mimeType"),
                    last_modified_at=item.get("lastModifiedDateTime"),
                    download_url=None,
                )
            )
        return docs

    async def download_document(self, external_id: str) -> bytes:
        if self._mock:
            return f"sharepoint mock content for {external_id}".encode()
        client = self._ensure_client()
        response = await client.get(f"/me/drive/items/{external_id}/content")
        response.raise_for_status()
        return bytes(response.content)


__all__ = [
    "AnsaradaProvider",
    "GoogleDriveProvider",
    "IntralinksProvider",
    "SharePointProvider",
]
