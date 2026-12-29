"""Generic provider slots: embedding / reranking / decision / doc-parse.

Each capability is a full ``base_url + model + api_key`` triple, same
principle as the ``FANY_LLM_PRIMARY_*`` / ``FANY_LLM_SECONDARY_*`` chat
slots, so any provider works by changing the triple:

================  =====================================================
capability        canonical env triple
================  =====================================================
``embedding``     ``FANY_EMBEDDING_BASE_URL`` / ``_MODEL`` / ``_API_KEY``
``reranking``     ``FANY_RERANKING_BASE_URL`` / ``_MODEL`` / ``_API_KEY``
``decision``      ``FANY_DECISION_BASE_URL`` / ``_MODEL`` / ``_API_KEY``
``doc_parse``     ``FANY_DOC_PARSE_BASE_URL`` / ``_MODEL`` / ``_API_KEY``
================  =====================================================

Deprecated aliases: the first Azure AI Foundry deployment used
``AZURE_OPENAI_<CAP>_ENDPOINT`` / ``_MODEL`` / ``_API_KEY`` names
(``AZURE_OPENAI_DOCUMENTINTELLIGENCE_*`` for doc-parse). Those keep
working so an existing ``.env`` needs no edit, but the canonical
``FANY_*`` triple takes precedence when both are set. Migrate by
renaming ``AZURE_OPENAI_EMBEDDING_ENDPOINT`` ->
``FANY_EMBEDDING_BASE_URL`` (etc.); values carry over unchanged.

``base_url`` is the provider root (e.g.
``https://<resource>.services.ai.azure.com`` for Azure AI Foundry).
Route construction strips any known provider path suffix already
present on the base (``/openai/v1``, ``/providers/cohere/v2/rerank``,
``/providers/cohere/v2/parse``, ``/providers/microsoft/v1/systemone``)
and appends the correct route per capability, so a root URL, an
OpenAI-compatible ``.../openai/v1`` URL, or a full capability endpoint
all resolve to the same call:

- embedding (OpenAI-compatible): Azure root -> ``{origin}/openai/v1``
  (the OpenAI client then posts ``/embeddings``); non-Azure bases are
  used as given.
- reranking (Cohere v2 wire): Azure -> ``{origin}/providers/cohere/v2/rerank``;
  other hosts -> ``{base}/v2/rerank`` (``{base}/rerank`` if the base
  already ends in ``/v2``).
- doc_parse (Cohere v2 parse): Azure -> ``{origin}/providers/cohere/v2/parse``;
  other hosts -> ``{base}/v2/parse`` (``{base}/parse`` after ``/v2``).
- decision (Microsoft system-one / JEV-compatible): Azure ->
  ``{origin}/providers/microsoft/v1/systemone``; other hosts ->
  ``{base}/systemone``.

Auth: ``Authorization: Bearer <key>`` always, plus the ``api-key``
header on Azure hosts (Azure AI Foundry accepts either depending on
route; sending both is harmless and covers both).

A partially configured triple (either naming scheme) is an error
naming the missing vars, never values. No triple at all means the
capability is simply unconfigured (``None``).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

SlotKind = Literal["embedding", "reranking", "decision", "doc_parse"]
SLOT_KINDS: tuple[SlotKind, ...] = ("embedding", "reranking", "decision", "doc_parse")

#: Canonical env prefix per capability (``<PREFIX>_BASE_URL/_MODEL/_API_KEY``).
CANONICAL_PREFIX: dict[SlotKind, str] = {
    "embedding": "FANY_EMBEDDING",
    "reranking": "FANY_RERANKING",
    "decision": "FANY_DECISION",
    "doc_parse": "FANY_DOC_PARSE",
}

#: Deprecated Azure alias prefix (``<PREFIX>_ENDPOINT/_MODEL/_API_KEY``).
AZURE_ALIAS_PREFIX: dict[SlotKind, str] = {
    "embedding": "AZURE_OPENAI_EMBEDDING",
    "reranking": "AZURE_OPENAI_RERANKING",
    "decision": "AZURE_OPENAI_DECISION",
    "doc_parse": "AZURE_OPENAI_DOCUMENTINTELLIGENCE",
}

_AZURE_HOST_SUFFIXES = (
    ".services.ai.azure.com",
    ".openai.azure.com",
    ".cognitiveservices.azure.com",
)

#: Known provider path suffixes stripped from a base URL before the
#: capability route is appended (longest first).
_KNOWN_SUFFIXES = (
    "/providers/cohere/v2/rerank",
    "/providers/cohere/v2/parse",
    "/providers/microsoft/v1/systemone",
    "/providers/cohere/v2",
    "/providers/microsoft/v1",
    "/openai/v1",
    "/openai",
)


class ProviderSlot(BaseModel):
    """One resolved capability triple.

    ``base_url`` is the configured root (suffixes stripped);
    :meth:`endpoint` builds the concrete call URL per capability.
    """

    kind: SlotKind
    base_url: str = Field(..., description="Provider root / OpenAI-compatible base URL.")
    model: str = Field(..., description="Model / deployment name for this capability.")
    api_key: str = Field(..., description="API key for this capability.")

    def endpoint(self) -> str:
        """Concrete URL to POST to for this capability."""
        return capability_endpoint(self.kind, self.base_url)

    def headers(self) -> dict[str, str]:
        """Auth headers for this slot (Bearer, + ``api-key`` on Azure)."""
        return auth_headers(self.base_url, self.api_key)


class PartialSlotError(ValueError):
    """A slot triple is partially configured; message names missing vars."""


def is_azure_host(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host.endswith(_AZURE_HOST_SUFFIXES)


def strip_known_suffixes(url: str) -> str:
    """Strip trailing slash + any known provider route suffix from ``url``."""
    cleaned = url.strip().rstrip("/")
    lowered = cleaned.lower()
    for suffix in _KNOWN_SUFFIXES:
        if lowered.endswith(suffix):
            return cleaned[: -len(suffix)].rstrip("/")
    return cleaned


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def normalize_openai_base_url(url: str) -> str:
    """OpenAI-compatible base URL for chat/embeddings.

    Azure root (or a base carrying another capability's route) becomes
    ``{origin}/openai/v1``; an Azure ``.../openai/v1`` base and any
    non-Azure base pass through (trailing slash stripped).
    """
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return cleaned
    if is_azure_host(cleaned):
        return f"{_origin(cleaned)}/openai/v1"
    return cleaned


def capability_endpoint(kind: SlotKind, base_url: str) -> str:
    """Build the POST URL for ``kind`` from a configured base URL."""
    base = strip_known_suffixes(base_url)
    if kind == "embedding":
        # OpenAI client appends /embeddings to this base.
        return normalize_openai_base_url(base)
    if is_azure_host(base):
        origin = _origin(base)
        if kind == "reranking":
            return f"{origin}/providers/cohere/v2/rerank"
        if kind == "doc_parse":
            return f"{origin}/providers/cohere/v2/parse"
        return f"{origin}/providers/microsoft/v1/systemone"
    if kind == "reranking":
        return f"{base}/rerank" if base.endswith("/v2") else f"{base}/v2/rerank"
    if kind == "doc_parse":
        return f"{base}/parse" if base.endswith("/v2") else f"{base}/v2/parse"
    return base if base.endswith("/systemone") else f"{base}/systemone"


def auth_headers(url: str, api_key: str) -> dict[str, str]:
    """Bearer auth, plus Azure's ``api-key`` header on Azure hosts."""
    headers = {"Authorization": f"Bearer {api_key}"}
    if is_azure_host(url):
        headers["api-key"] = api_key
    return headers


def _triple(
    environ: Mapping[str, str], prefix: str, base_suffix: str
) -> tuple[tuple[str, str, str], list[str]]:
    names = (f"{prefix}_{base_suffix}", f"{prefix}_MODEL", f"{prefix}_API_KEY")
    values = tuple((environ.get(name) or "").strip() for name in names)
    missing = [name for name, val in zip(names, values, strict=True) if not val]
    return (values[0], values[1], values[2]), missing


def slot_from_env(
    kind: SlotKind, environ: Mapping[str, str] | None = None
) -> ProviderSlot | None:
    """Resolve a capability slot from env, canonical names first.

    Returns ``None`` when neither naming scheme is configured at all.
    Raises :class:`PartialSlotError` naming the missing vars when a
    triple is partially set (canonical checked first; a complete
    canonical triple wins over any alias state).
    """
    env: Mapping[str, str] = os.environ if environ is None else environ
    canonical, canonical_missing = _triple(env, CANONICAL_PREFIX[kind], "BASE_URL")
    if all(canonical):
        return ProviderSlot(
            kind=kind, base_url=strip_known_suffixes(canonical[0]),
            model=canonical[1], api_key=canonical[2],
        )
    if len(canonical_missing) < 3:
        raise PartialSlotError(
            f"{kind} slot partially configured; missing: {', '.join(canonical_missing)}"
        )
    alias, alias_missing = _triple(env, AZURE_ALIAS_PREFIX[kind], "ENDPOINT")
    if all(alias):
        return ProviderSlot(
            kind=kind, base_url=strip_known_suffixes(alias[0]),
            model=alias[1], api_key=alias[2],
        )
    if len(alias_missing) < 3:
        raise PartialSlotError(
            f"{kind} slot partially configured (deprecated "
            f"{AZURE_ALIAS_PREFIX[kind]}_* alias); missing: {', '.join(alias_missing)} "
            f"(or set the canonical {CANONICAL_PREFIX[kind]}_BASE_URL/_MODEL/_API_KEY)"
        )
    return None


def slot_from_values(
    kind: SlotKind,
    canonical: tuple[str, str, str],
    alias: tuple[str, str, str],
) -> ProviderSlot | None:
    """Same resolution as :func:`slot_from_env` from already-parsed values.

    Used by ``Settings`` so boot validation and env-direct callers share
    one precedence/partial rule.
    """
    env: dict[str, str] = {}
    for prefix, base_suffix, values in (
        (CANONICAL_PREFIX[kind], "BASE_URL", canonical),
        (AZURE_ALIAS_PREFIX[kind], "ENDPOINT", alias),
    ):
        for suffix, val in zip((base_suffix, "MODEL", "API_KEY"), values, strict=True):
            if val:
                env[f"{prefix}_{suffix}"] = val
    return slot_from_env(kind, env)


__all__ = [
    "AZURE_ALIAS_PREFIX",
    "CANONICAL_PREFIX",
    "SLOT_KINDS",
    "PartialSlotError",
    "ProviderSlot",
    "SlotKind",
    "auth_headers",
    "capability_endpoint",
    "is_azure_host",
    "normalize_openai_base_url",
    "slot_from_env",
    "slot_from_values",
    "strip_known_suffixes",
]
