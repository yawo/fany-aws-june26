"""Presidio contract fixture — mock anonymisation for unit tests.

Used by AGENTS_01 and AGENTS_03 when `PRESIDIO_ENABLED=false`. The shape here
is the contract that the real Presidio service must satisfy once enabled:
    POST /anonymise   {"text": str, "entities": list[str]}
    -> 200 {"anonymised": str, "findings": list[dict]}
"""

from __future__ import annotations

import re
from typing import Any

#: Entities the mock knows how to redact. Mirrors Presidio's default set.
DEFAULT_ENTITIES: tuple[str, ...] = (
    "PERSON",
    "EMAIL_ADDRESS",
    "IBAN_CODE",
    "CREDIT_CARD",
    "ORGANIZATION",
    "LOCATION",
    "PHONE_NUMBER",
)

#: Mapping entity -> regex pattern used by the mock.
PATTERNS: dict[str, str] = {
    "PERSON": r"\b(?:Mr|Mrs|Ms|Dr)\.?\s+[A-Z][a-zA-Z]+\b",
    "EMAIL_ADDRESS": r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b",
    "PHONE_NUMBER": r"\+?\d[\d\s().-]{7,}\d",
    "IBAN_CODE": r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b",
    "LOCATION": r"\b[A-Z][a-zA-Z]+,\s[A-Z][a-zA-Z]+\b",
    "ORGANIZATION": r"\b[A-Z][A-Za-z]+(?:\s[A-Z][A-Za-z]+)*\s(?:GmbH|AG|S\.A\.|Ltd|Inc)\b",
    "CREDIT_CARD": r"\b(?:\d[ -]*?){13,16}\b",
}


def anonymise(text: str, entities: list[str] | None = None) -> dict[str, Any]:
    """Return a mock Presidio anonymise response for ``text``.

    Replaces each detected entity occurrence with ``<ENTITY>`` and reports the
    findings so callers can assert on what was redacted.
    """
    selected = entities or list(DEFAULT_ENTITIES)
    findings: list[dict[str, Any]] = []
    anonymised = text

    for entity in selected:
        pattern = PATTERNS.get(entity)
        if pattern is None:
            continue
        for match in re.finditer(pattern, anonymised):
            findings.append(
                {
                    "entity_type": entity,
                    "start": match.start(),
                    "end": match.end(),
                    "text": match.group(),
                }
            )
        anonymised = re.sub(pattern, f"<{entity}>", anonymised)

    return {
        "anonymised": anonymised,
        "findings": findings,
    }


def mock_anonymise_response(text: str, entities: list[str] | None = None) -> dict[str, Any]:
    """Alias kept for callers that think in HTTP response shapes."""
    return anonymise(text, entities)
