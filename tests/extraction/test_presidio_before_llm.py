"""Presidio-before-LLM: when policy requires anonymisation before an external
LLM, Presidio is called on text; fixture from
``packages/fany-config/presidio_fixture.py`` used when PRESIDIO_ENABLED=false.

Gated by ``REQUIRES_AGENTS_08=1`` (AGENTS_03 contract).
"""

from __future__ import annotations

import os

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
def requires_agents_08(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REQUIRES_AGENTS_08", "1")
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")


def test_presidio_fixture_redacts_pii_before_llm(
    requires_agents_08,
) -> None:
    text, skipped = anonymise_text(
        "Contact ceo@acme.example about Revenue. IBAN DE89370400440532013000."
    )
    # PRESIDIO_ENABLED=false -> mock fixture used, skipped=True.
    assert skipped is True
    assert "ceo@acme.example" not in text
    assert "DE89370400440532013000" not in text
    assert "<EMAIL_ADDRESS>" in text
    assert "<IBAN_CODE>" in text


def test_llm_verdict_receives_anonymised_text(
    requires_agents_08, monkeypatch: pytest.MonkeyPatch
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


def test_presidio_skipped_when_not_required() -> None:
    # Default: REQUIRES_AGENTS_08 unset -> no anonymisation, text unchanged.
    os.environ.pop("REQUIRES_AGENTS_08", None)
    text, skipped = anonymise_text("plain text ceo@acme.example")
    assert skipped is True
    assert text == "plain text ceo@acme.example"
