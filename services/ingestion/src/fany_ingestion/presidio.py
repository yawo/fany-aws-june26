"""Presidio anonymisation client.

AGENTS_01 calls Presidio (owned by AGENTS_08). When ``PRESIDIO_ENABLED=false``
(dev default) the anonymise endpoint returns the input unchanged with a
``X-Presidio-Skipped: true`` header and uses the mock fixture from
``fany_config.presidio_fixture`` so callers still get a redacted payload for
known PII patterns.
"""

from __future__ import annotations

from dataclasses import dataclass

from fany_config.presidio_fixture import anonymise as mock_anonymise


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
) -> AnonymiseResult:
    """Anonymise ``text``.

    When Presidio is disabled, returns the mock-fixture redaction (so PII
    patterns are still removed in dev) flagged as ``skipped=True`` so callers
    can set the ``X-Presidio-Skipped`` header. When enabled, this would POST to
    ``{presidio_endpoint}/anonymise``; the real HTTP call is owned by AGENTS_08
    and wired when the service is live.
    """
    if not presidio_enabled:
        out = mock_anonymise(text, entities)
        return AnonymiseResult(
            anonymised=out["anonymised"],
            findings=out["findings"],
            skipped=True,
        )
    # Real Presidio HTTP call: AGENTS_08 owns the service. We keep the contract
    # here so flipping the flag routes to it without changing business logic.
    raise NotImplementedError(
        "Real Presidio HTTP client is owned by AGENTS_08; enable once deployed."
    )
