"""Coverage map → document request list (AGENTS_31) + Q&A gap (AGENTS_30.4).

Gate: the request list names the missing statements with the analysis each
blocks, renders in French, and marking one received flips it on the next run.
"""

from __future__ import annotations

from fany_ingestion import create_app
from fany_ingestion.registry import DocumentRegistry
from fastapi.testclient import TestClient

DEAL = "01J0DEAL0000000000000000R1"


def _client(registry: DocumentRegistry) -> TestClient:
    return TestClient(create_app(registry=registry))


def test_request_list_names_missing_and_blocks(registry: DocumentRegistry) -> None:
    client = _client(registry)
    client.post(
        f"/documents/{DEAL}/checklist",
        json={"types": ["annual_report", "audit_opinion", "interim"]},
    )
    body = client.get(f"/documents/{DEAL}/request-list").json()
    kinds = [i["kind"] for i in body["items"]]
    assert kinds == ["annual_report", "audit_opinion", "interim"]  # ranked
    # Each item names the analysis it blocks + why.
    annual = body["items"][0]
    assert "EBITDA" in annual["blocks"]
    assert annual["why"]
    # Copyable text is present.
    assert "Document request list" in body["text"]
    assert "annual_report" in body["text"]


def test_request_list_french(registry: DocumentRegistry) -> None:
    client = _client(registry)
    client.post(f"/documents/{DEAL}/checklist", json={"types": ["annual_report"]})
    body = client.get(f"/documents/{DEAL}/request-list", params={"language": "fr"}).json()
    assert "Liste de documents demandés" in body["text"]
    assert "Normalisation" in body["items"][0]["blocks"]


def test_marking_received_drops_item_next_run(registry: DocumentRegistry) -> None:
    client = _client(registry)
    client.post(
        f"/documents/{DEAL}/checklist", json={"types": ["annual_report", "audit_opinion"]}
    )
    assert len(client.get(f"/documents/{DEAL}/request-list").json()["items"]) == 2
    # Advisor delivers the annual report -> mark received.
    client.patch(f"/documents/{DEAL}/checklist/annual_report", json={"status": "received"})
    items = client.get(f"/documents/{DEAL}/request-list").json()["items"]
    assert [i["kind"] for i in items] == ["audit_opinion"]


def test_qa_not_found_appends_requested_item(registry: DocumentRegistry) -> None:
    """AGENTS_30.4: a not-found Q&A marks the needed doc-kind requested."""
    client = _client(registry)
    resp = client.post(
        f"/documents/{DEAL}/coverage/request", json={"kind": "covenant_compliance"}
    )
    assert resp.status_code == 201
    # It now shows on the coverage map and the request list.
    coverage = client.get(f"/documents/{DEAL}/coverage").json()
    assert {"kind": "covenant_compliance"} in coverage["requested"]
    kinds = [i["kind"] for i in client.get(f"/documents/{DEAL}/request-list").json()["items"]]
    assert "covenant_compliance" in kinds
