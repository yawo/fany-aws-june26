"""Presidio-before-LLM (FULL_REVIEW_1 G3): anonymisation is **on by default**.

The PRD Moat 4 + Layer 1 table mandate "Presidio anonymisation ... before any
external LLM call". The mock fixture from
``packages/fany-config/presidio_fixture.py`` is used when
``PRESIDIO_ENABLED=false`` (dev/hermetic) so PII is still redacted; turn it off
only with ``FANY_LLM_ANONYMISE=off``.
"""

from __future__ import annotations

import pytest
from fany_graph.linker.judgment import anonymise_text, llm_verdict

#: A line item node carrying PII in its footnote text.
_LINE_ITEM = {
    "label": "LineItem",
    "name": "Revenue",
    "reported_label": "Revenue",
    "canonical_ifrs": "Revenue",
}
_FOOTNOTE = {
    "label": "Footnote",
    "name": "Revenue note",
    "extra": {
        "text": "Contact ceo@acme.example about Revenue. IBAN DE89370400440532013000.",
    },
}


@pytest.fixture
def anonymise_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # FULL_REVIEW_1 G3: anonymisation is on by default; explicitly ensure the
    # mock fixture path (PRESIDIO_ENABLED=false) is used.
    monkeypatch.delenv("FANY_LLM_ANONYMISE", raising=False)
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")


def test_presidio_fixture_redacts_pii_before_llm(anonymise_on) -> None:
    text, skipped = anonymise_text(
        "Contact ceo@acme.example about Revenue. IBAN DE89370400440532013000."
    )
    # PRESIDIO_ENABLED=false -> mock fixture used, skipped=True (no real HTTP).
    assert skipped is True
    assert "ceo@acme.example" not in text
    assert "DE89370400440532013000" not in text
    assert "<EMAIL_ADDRESS>" in text
    assert "<IBAN_CODE>" in text


def test_anonymise_on_by_default_redacts_pii(monkeypatch: pytest.MonkeyPatch) -> None:
    # FULL_REVIEW_1 G3: with no flags set, anonymisation is ON (GDPR default-strict).
    monkeypatch.delenv("FANY_LLM_ANONYMISE", raising=False)
    monkeypatch.delenv("REQUIRES_AGENTS_08", raising=False)
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")
    text, skipped = anonymise_text("plain text ceo@acme.example")
    assert skipped is True
    # The mock fixture redacts the email even in the default posture.
    assert "ceo@acme.example" not in text
    assert "<EMAIL_ADDRESS>" in text


def test_llm_verdict_receives_anonymised_text(
    anonymise_on, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, str] = {}

    def fake_judgment(category: str, messages: list[dict[str, str]]) -> str:
        captured["content"] = messages[-1]["content"]
        return "RELATION=QUALIFIES;CONF=0.9"

    relation, conf, via = llm_verdict(_LINE_ITEM, _FOOTNOTE, judgment_fn=fake_judgment)
    assert relation == "QUALIFIES"
    assert conf >= 0.8
    # The PII must not have reached the (mocked) LLM prompt.
    assert "ceo@acme.example" not in captured["content"]
    assert "DE89370400440532013000" not in captured["content"]
    assert "<EMAIL_ADDRESS>" in captured["content"]


def test_anonymise_off_when_flag_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    # FULL_REVIEW_1 G3: FANY_LLM_ANONYMISE=off disables anonymisation (text unchanged).
    monkeypatch.setenv("FANY_LLM_ANONYMISE", "off")
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")
    text, skipped = anonymise_text("plain text ceo@acme.example")
    assert skipped is True
    assert text == "plain text ceo@acme.example"
