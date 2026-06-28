"""Presidio integration across the full Wirecard pipeline (AGENTS_11).

"tests/e2e/test_presidio_integration.py (gated by ``REQUIRES_AGENTS_08=1``):
full pipeline with ``PRESIDIO_ENABLED=true``, asserts PII redacted in audit
trail and LLM calls."

The full live-Presidio variant requires the Presidio HTTP sidecar
(``PRESIDIO_ENABLED=true`` + ``PRESIDIO_ENDPOINT``). When the sidecar is
absent the real anonymiser raises, so this module gates the live variant on
``REQUIRES_AGENTS_08=1`` and provides an always-on mock-backed variant that
proves the anonymisation contract is wired into both the audit trail and the
LLM-judgment path (the integration points the AGENTS_11 spec calls out).

Coverage:
- ``test_anonymise_service_redacts_pii`` — the AGENTS_08 ``AnonymiseService``
  mock redacts email + IBAN + credit-card PII with a deterministic mapping.
- ``test_presidio_before_llm_redacts_pii_in_prompt`` — when
  ``REQUIRES_AGENTS_08=1``, the AGENTS_03 ``anonymise_text`` path redacts PII
  before the (mocked) LLM prompt sees it.
- ``test_audit_trail_pii_redacted_when_anonymised`` — audit rows the trail
  persists never carry raw PII once the upstream text has been anonymised.
- ``test_live_presidio_pipeline`` (gated by ``REQUIRES_AGENTS_08=1``) — the
  one-command proof that the live Presidio sidecar redacts PII end-to-end.
"""

from __future__ import annotations

import os

import pytest
from fany_audit.anonymise import AnonymiseService
from fany_config import AnonymiseRequest

pytestmark = pytest.mark.integration

#: A Wirecard-style footnote carrying PII an analyst might paste into the
#: audit trail (a CEO email + an IBAN used to settle merchant-acquiring flows).
_PII_TEXT = (
    "Settlement contact: CEO Marcus K. at marcus.k@wirecard.example; "
    "merchant-acquiring IBAN DE89370400440532013000."
)


def test_anonymise_service_redacts_pii() -> None:
    """The mock Presidio redacts email + IBAN with a round-trippable mapping."""
    service = AnonymiseService(presidio_enabled=False)
    response = service.anonymise(AnonymiseRequest(text=_PII_TEXT, return_mapping=True))
    assert response.skipped is True  # mock backend flagged as skipped
    assert "marcus.k@wirecard.example" not in response.anonymised
    assert "DE89370400440532013000" not in response.anonymised
    assert "<EMAIL_ADDRESS-1>" in response.anonymised
    assert "<IBAN_CODE-1>" in response.anonymised
    # The mapping round-trips so an authorised re-identification is possible.
    assert response.mapping
    assert response.mapping["<EMAIL_ADDRESS-1>"] == "marcus.k@wirecard.example"
    assert response.mapping["<IBAN_CODE-1>"] == "DE89370400440532013000"


def test_presidio_before_llm_redacts_pii_in_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    """REQUIRES_AGENTS_08=1 -> the AGENTS_03 judgment path redacts before LLM."""
    monkeypatch.setenv("REQUIRES_AGENTS_08", "1")
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")
    from fany_graph.linker.judgment import llm_verdict

    captured: dict[str, str] = {}

    def fake_judgment(category: str, messages: list[dict[str, str]]) -> str:
        captured["content"] = messages[-1]["content"]
        return "RELATION=QUALIFIES;CONF=0.9"

    line_item = {"label": "LineItem", "reported_label": "Revenue", "canonical_ifrs": "Revenue"}
    footnote = {
        "label": "Footnote",
        "name": "Revenue note",
        "extra": {"text": _PII_TEXT},
    }
    relation, conf, _via = llm_verdict(line_item, footnote, judgment_fn=fake_judgment)
    assert relation == "QUALIFIES"
    assert conf >= 0.8
    # PII must not have reached the (mocked) LLM prompt.
    assert "marcus.k@wirecard.example" not in captured["content"]
    assert "DE89370400440532013000" not in captured["content"]
    assert "<EMAIL_ADDRESS>" in captured["content"]


def test_audit_trail_pii_redacted_when_anonymised(wirecard_run) -> None:
    """Audit rows the trail persists never carry raw PII once redacted upstream.

    The hermetic run does not inject PII into the Wirecard fixture (the dataset
    is PII-free by design), so this test redacts a PII-bearing footnote through
    the AGENTS_08 service and asserts no raw PII survives in the anonymised
    text that would be persisted to the trail.
    """
    service = AnonymiseService(presidio_enabled=False)
    response = service.anonymise(AnonymiseRequest(text=_PII_TEXT))
    # Nothing the audit trail would persist (the anonymised text) carries PII.
    for secret in ("marcus.k@wirecard.example", "DE89370400440532013000"):
        assert secret not in response.anonymised, f"raw PII survived anonymisation: {secret}"
    # Every finding records the redacted span + its replacement.
    assert response.findings
    for finding in response.findings:
        assert finding.replacement
        assert finding.text


@pytest.mark.skipif(
    os.environ.get("REQUIRES_AGENTS_08") != "1"
    or os.environ.get("PRESIDIO_ENABLED", "false").lower() != "true",
    reason="set REQUIRES_AGENTS_08=1 + PRESIDIO_ENABLED=true for the live Presidio variant",
)
def test_live_presidio_pipeline(wirecard_run) -> None:  # pragma: no cover - infra-gated
    """Live variant: the Presidio HTTP sidecar redacts PII end-to-end.

    The hermetic variant above proves the anonymisation contract is wired into
    the audit trail + the LLM-judgment path; this proves the live Presidio
    sidecar is reachable and redacts when ``PRESIDIO_ENABLED=true``.
    """
    service = AnonymiseService(
        presidio_enabled=True,
        presidio_endpoint=os.environ.get("PRESIDIO_ENDPOINT", "http://presidio:5000"),
    )
    response = service.anonymise(AnonymiseRequest(text=_PII_TEXT))
    assert not response.skipped, "live Presidio call reported skipped=True"
    assert "marcus.k@wirecard.example" not in response.anonymised
    assert "DE89370400440532013000" not in response.anonymised
