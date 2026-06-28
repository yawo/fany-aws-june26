"""test_export: export JSON schema-valid + signed URL works (AGENTS_08)."""

from __future__ import annotations

import json

from fany_config import AuditEvent, AuditEventType

DEAL = "01J0DEAL000000000000000001"


def _seed(store) -> None:
    for i in range(3):
        store.append(
            AuditEvent(
                ts=f"2026-06-27T00:00:0{i}+00:00",
                event=AuditEventType.RULE_FIRED,
                actor="fany-rules",
                deal_id=DEAL,
                rules_version="1.0.0",
                input_ref=f"01J0LI00000000000000000{i}",
                output_ref=f"01J0ADJ000000000000000{i}",
                source_refs=[f"01J0LI00000000000000000{i}"],
                confidence=0.9 - i * 0.1,
                extra={"rule_id": "cfi.expense.add_back.one_off", "i": i},
            )
        )


def test_export_is_schema_valid(store, exporter) -> None:
    _seed(store)
    payload = exporter.export(DEAL)
    assert payload["deal_id"] == DEAL
    assert payload["count"] == 3
    assert payload["schema_version"] == "1.0.0"
    # Every row validates against the AuditEvent schema.
    for row in payload["events"]:
        AuditEvent.model_validate(row)


def test_export_is_deterministic(store, exporter) -> None:
    _seed(store)
    first = exporter.export(DEAL)
    second = exporter.export(DEAL)
    # Same canonical bytes (signature + events), modulo exported_at.
    first["exported_at"] = "x"
    second["exported_at"] = "x"
    assert first == second
    assert first["signature"] == second["signature"]


def test_export_signature_verifies(store, exporter) -> None:
    _seed(store)
    payload = exporter.export(DEAL)
    assert exporter.verify(payload) is True
    # Tampering breaks the signature.
    tampered = json.loads(json.dumps(payload))
    tampered["events"][0]["confidence"] = 0.1
    assert exporter.verify(tampered) is False


def test_export_endpoint_returns_signed_url(client, store) -> None:
    _seed(store)
    r = client.post(f"/audit/export?deal_id={DEAL}")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 3
    assert body["signature"]
    assert body["download_url"].endswith(f"/{DEAL}/download")
    # The download URL resolves to the signed JSON.
    download = client.get(body["download_url"])
    assert download.status_code == 200
    assert download.headers["X-Audit-Signature"] == body["signature"]
    payload = download.json()
    assert payload["count"] == 3
    assert download.headers["content-disposition"].startswith("attachment")


def test_export_empty_deal_returns_zero(store, exporter) -> None:
    payload = exporter.export("01J0EMPTY00000000000000000")
    assert payload["count"] == 0
    assert payload["signature"]
