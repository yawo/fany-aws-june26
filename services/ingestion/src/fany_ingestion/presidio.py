"""Presidio anonymisation client (AGENTS_01 calls AGENTS_08).

When ``PRESIDIO_ENABLED=false`` (dev default) the anonymise endpoint returns
the mock-fixture redaction (so PII patterns are still removed in dev) flagged
as ``skipped=True`` so callers set the ``X-Presidio-Skipped`` header. When
enabled, the client POSTs to ``{presidio_endpoint}/anonymise`` against the
AGENTS_08 Presidio service (contract in
:mod:`fany_config.anonymise`) and returns the redacted text flagged
``skipped=False``.

The real HTTP call mirrors :class:`fany_audit.anonymise.AnonymiseService` so
both consumers (AGENTS_01 on upload, AGENTS_03 before an external LLM call)
hit the same ``POST /anonymise`` contract regardless of which backend is
live. Errors degrade to a clear ``RuntimeError`` rather than silently leaking
PII (the GDPR default-strict posture).
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from fany_config.anonymise import AnonymiseResponse
from fany_config.presidio_fixture import DEFAULT_ENTITIES
from fany_config.presidio_fixture import anonymise as mock_anonymise

log = logging.getLogger("fany_ingestion.presidio")

#: Default HTTP timeout for the Presidio anonymise call (seconds).
DEFAULT_TIMEOUT = 10.0


@dataclass(frozen=True)
class AnonymiseResult:
    anonymised: str
    findings: list[dict[str, object]]
    skipped: bool


def anonymise(
    text: str,
    *,
    presidio_enabled: bool,
    presidio_endpoint: str | None = None,
    entities: list[str] | None = None,
    locale: str | None = None,
    return_mapping: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
) -> AnonymiseResult:
    """Anonymise ``text``.

    When Presidio is disabled, returns the mock-fixture redaction flagged as
    ``skipped=True``. When enabled, POSTs to
    ``{presidio_endpoint}/anonymise`` (the AGENTS_08 contract) and returns the
    anonymised text + findings flagged ``skipped=False``. The real call never
    silently leaks PII: a transport/parse failure raises ``RuntimeError`` so
    the caller surfaces a 502 rather than forwarding the original text.
    """
    if not presidio_enabled:
        out = mock_anonymise(text, entities)
        return AnonymiseResult(
            anonymised=out["anonymised"],
            findings=out["findings"],
            skipped=True,
        )
    if not presidio_endpoint:
        raise RuntimeError(
            "PRESIDIO_ENABLED=true but PRESIDIO_ENDPOINT is unset; "
            "configure the AGENTS_08 Presidio service URL."
        )
    response = _presidio_http(
        presidio_endpoint,
        text=text,
        entities=entities or list(DEFAULT_ENTITIES),
        locale=locale,
        return_mapping=return_mapping,
        timeout=timeout,
    )
    findings = [f.model_dump(mode="json") for f in response.findings]
    return AnonymiseResult(
        anonymised=response.anonymised,
        findings=findings,
        skipped=False,
    )


def _presidio_http(
    endpoint: str,
    *,
    text: str,
    entities: list[str],
    locale: str | None,
    return_mapping: bool,
    timeout: float,
) -> AnonymiseResponse:
    """POST ``{endpoint}/anonymise`` and validate the AGENTS_08 response.

    The request body is the published :class:`AnonymiseRequest` contract so
    the real Presidio backend (or any OpenAI-style anonymiser that honours it)
    satisfies the same shape the mock fixture does. A non-2xx response or a
    JSON shape that fails :class:`AnonymiseResponse` validation raises
    ``RuntimeError`` so the caller fails closed (never leaks the original PII).
    """
    payload: dict[str, Any] = {
        "text": text,
        "entities": entities,
        "return_mapping": return_mapping,
    }
    if locale is not None:
        payload["locale"] = locale
    data = json.dumps(payload).encode("utf-8")
    url = f"{endpoint.rstrip('/')}/anonymise"
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        log.warning("presidio anonymise HTTP call failed: %s", exc)
        raise RuntimeError(f"presidio anonymise failed: {exc}") from exc
    try:
        parsed = json.loads(body)
    except ValueError as exc:
        raise RuntimeError(f"presidio anonymise returned non-JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("presidio anonymise returned a non-object JSON body")
    try:
        return AnonymiseResponse.model_validate(parsed)
    except ValueError as exc:
        raise RuntimeError(f"presidio anonymise response failed validation: {exc}") from exc


__all__ = ["AnonymiseResult", "anonymise"]
