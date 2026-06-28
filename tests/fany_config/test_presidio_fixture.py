from __future__ import annotations

from fany_config.presidio_fixture import (
    DEFAULT_ENTITIES,
    anonymise,
    mock_anonymise_response,
)


def test_email_redacted() -> None:
    text = "Contact ceo@acme.example for details."
    out = anonymise(text)
    assert "ceo@acme.example" not in out["anonymised"]
    assert "<EMAIL_ADDRESS>" in out["anonymised"]
    assert any(f["entity_type"] == "EMAIL_ADDRESS" for f in out["findings"])


def test_iban_redacted() -> None:
    text = "Pay to IBAN DE89370400440532013000."
    out = anonymise(text)
    assert "DE89370400440532013000" not in out["anonymised"]
    assert "<IBAN_CODE>" in out["anonymised"]


def test_entity_filter() -> None:
    text = "ceo@acme.example and +1 415 555 2671"
    out = anonymise(text, entities=["EMAIL_ADDRESS"])
    assert "<EMAIL_ADDRESS>" in out["anonymised"]
    # Phone not requested, so left untouched.
    assert "415 555 2671" in out["anonymised"]


def test_mock_response_alias_matches() -> None:
    text = "Dr Alice Smith at alice@example.com"
    a = anonymise(text)
    b = mock_anonymise_response(text)
    assert a == b


def test_default_entities_present() -> None:
    for entity in ("PERSON", "EMAIL_ADDRESS", "IBAN_CODE", "ORGANIZATION"):
        assert entity in DEFAULT_ENTITIES
