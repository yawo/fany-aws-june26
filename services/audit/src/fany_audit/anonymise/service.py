"""Presidio anonymisation service (AGENTS_08).

Owns the ``POST /anonymise`` contract published in ``fany_config.anonymise``.
Default-strict for the EU roster (GDPR); the real Presidio HTTP backend is
called when ``PRESIDIO_ENABLED=true``, otherwise the in-process mock redactor
(reusing the PII patterns from ``fany_config.presidio_fixture``) redacts known
PII so dev + hermetic tests still get a redacted payload flagged
``skipped=True``.

The mock is deterministic: the same input + entities always produce the same
anonymised text + mapping, so the round-trip test is stable. Replacements are
numbered per entity type (``<EMAIL_ADDRESS-1>``, ``<EMAIL_ADDRESS-2>`` ...) so a
re-identification mapping round-trips even when the same PII value repeats.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any

from fany_config import (
    AnonymiseFinding,
    AnonymiseRequest,
    AnonymiseResponse,
)
from fany_config.presidio_fixture import DEFAULT_ENTITIES, PATTERNS

log = logging.getLogger("fany_audit.anonymise")


class AnonymiseService:
    """Presidio anonymisation service (AGENTS_08 owns it).

    ``presidio_endpoint`` is the real Presidio analyzer+anonymizer HTTP service
    (deployed as a sidecar; AGENTS_00 owns the image). When
    ``presidio_enabled`` is False, the mock redactor is used so the contract is
    exercised end-to-end in dev without the real service.
    """

    def __init__(
        self,
        *,
        presidio_enabled: bool = False,
        presidio_endpoint: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self._enabled = presidio_enabled
        self._endpoint = presidio_endpoint or "http://presidio:5000"
        self._timeout = timeout

    def anonymise(self, request: AnonymiseRequest) -> AnonymiseResponse:
        entities = request.entities or list(DEFAULT_ENTITIES)
        if not self._enabled:
            return self._mock(request, entities)
        return self._presidio(request, entities)

    def _mock(self, request: AnonymiseRequest, entities: list[str]) -> AnonymiseResponse:
        text = request.text
        # Collect every match across every requested entity against the ORIGINAL
        # text in a single pass, then build the anonymised text by slicing on
        # the (now stable) start/end offsets. This guarantees findings + mapping
        # are consistent with the returned anonymised string (the
        # presidio_fixture mock replaces progressively, which shifts offsets).
        raw: list[tuple[int, int, str, str]] = []
        for entity in entities:
            pattern = PATTERNS.get(entity)
            if pattern is None:
                continue
            for match in re.finditer(pattern, text):
                raw.append((match.start(), match.end(), entity, match.group()))
        # Drop overlaps: prefer the longer / earlier span so a CREDIT_CARD run
        # nested inside a PHONE_NUMBER does not double-redact.
        raw.sort(key=lambda t: (t[0], -(t[1] - t[0])))
        deduped: list[tuple[int, int, str, str]] = []
        last_end = -1
        for start, end, entity, original in raw:
            if start < last_end:
                continue  # overlaps a kept span
            deduped.append((start, end, entity, original))
            last_end = end

        findings: list[AnonymiseFinding] = []
        mapping: dict[str, str] = {}
        counters: dict[str, int] = {}
        out_parts: list[str] = []
        cursor = 0
        for start, end, entity, original in deduped:
            out_parts.append(text[cursor:start])
            counters[entity] = counters.get(entity, 0) + 1
            replacement = f"<{entity}-{counters[entity]}>"
            out_parts.append(replacement)
            findings.append(
                AnonymiseFinding(
                    entity_type=entity,
                    start=start,
                    end=end,
                    text=original,
                    replacement=replacement,
                )
            )
            mapping[replacement] = original
            cursor = end
        out_parts.append(text[cursor:])
        anonymised = "".join(out_parts)
        return AnonymiseResponse(
            anonymised=anonymised,
            findings=findings,
            mapping=mapping if request.return_mapping else None,
            skipped=True,
            locale=request.locale,
            entities=entities,
        )

    def _presidio(
        self, request: AnonymiseRequest, entities: list[str]
    ) -> AnonymiseResponse:  # pragma: no cover
        """Call the real Presidio analyzer+anonymizer HTTP service.

        POST {endpoint}/anonymise  ->  AnonymiseResponse. The real service is
        owned by AGENTS_08; this path is exercised in integration only. Errors
        degrade to a clear 502 rather than silently leaking PII.
        """
        payload: dict[str, Any] = {
            "text": request.text,
            "entities": entities,
            "locale": request.locale,
            "return_mapping": request.return_mapping,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self._endpoint}/anonymise",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310
                body = resp.read().decode("utf-8")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("presidio HTTP call failed: %s", exc)
            raise RuntimeError(f"presidio anonymise failed: {exc}") from exc
        return AnonymiseResponse.model_validate(json.loads(body))


def build_service(
    *, presidio_enabled: bool = False, presidio_endpoint: str | None = None
) -> AnonymiseService:
    """Factory used by the FastAPI app (reads settings lazily)."""
    return AnonymiseService(
        presidio_enabled=presidio_enabled,
        presidio_endpoint=presidio_endpoint,
    )


__all__ = ["AnonymiseService", "build_service"]
