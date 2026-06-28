"""test_anonymise: PII redacted; mapping round-trips (AGENTS_08)."""

from __future__ import annotations

from fany_config import AnonymiseRequest

TEXT = (
    "Contact ceo@acme.example or Dr Alice Smith. "
    "Pay to IBAN DE89370400440532013000. "
    "Reach Dr Alice Smith at alice@example.com."
)


def test_emails_ibans_persons_redacted(anonymiser) -> None:
    resp = anonymiser.anonymise(AnonymiseRequest(text=TEXT))
    assert "ceo@acme.example" not in resp.anonymised
    assert "alice@example.com" not in resp.anonymised
    assert "DE89370400440532013000" not in resp.anonymised
    assert "<EMAIL_ADDRESS-1>" in resp.anonymised
    assert "<IBAN_CODE-1>" in resp.anonymised
    assert resp.skipped is True  # mock backend flagged as skipped
    entity_types = {f.entity_type for f in resp.findings}
    assert {"EMAIL_ADDRESS", "IBAN_CODE", "PERSON"} <= entity_types


def test_mapping_round_trips(anonymiser) -> None:
    resp = anonymiser.anonymise(AnonymiseRequest(text=TEXT, return_mapping=True))
    assert resp.mapping is not None
    restored = resp.anonymised
    for token, original in resp.mapping.items():
        restored = restored.replace(token, original)
    assert restored == TEXT


def test_repeated_pii_gets_distinct_tokens(anonymiser) -> None:
    resp = anonymiser.anonymise(AnonymiseRequest(text=TEXT, return_mapping=True))
    email_tokens = [f.replacement for f in resp.findings if f.entity_type == "EMAIL_ADDRESS"]
    assert len(email_tokens) == 2
    assert email_tokens[0] != email_tokens[1]


def test_entity_filter_limits_redaction(anonymiser) -> None:
    resp = anonymiser.anonymise(
        AnonymiseRequest(text=TEXT, entities=["EMAIL_ADDRESS"], return_mapping=True)
    )
    # IBAN + PERSON left untouched when not requested.
    assert "DE89370400440532013000" in resp.anonymised
    assert "<EMAIL_ADDRESS-1>" in resp.anonymised
    assert all(f.entity_type == "EMAIL_ADDRESS" for f in resp.findings)


def test_http_endpoint_redacts(client) -> None:
    r = client.post("/anonymise", json={"text": TEXT, "return_mapping": True})
    assert r.status_code == 200
    body = r.json()
    assert "ceo@acme.example" not in body["anonymised"]
    assert body["skipped"] is True
    assert body["mapping"]


def test_no_pii_returns_text_unchanged(anonymiser) -> None:
    resp = anonymiser.anonymise(AnonymiseRequest(text="No PII here, just numbers 12345."))
    assert resp.anonymised == "No PII here, just numbers 12345."
    assert resp.findings == []
