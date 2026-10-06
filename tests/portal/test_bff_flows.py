"""End-to-end BFF flows against mocked upstreams (AGENTS_10 success criteria).

These complement the per-feature tests: they walk a full analyst journey
(login -> upload -> checklist -> run -> pack -> simulator -> feedback ->
audit) through the BFF only, proving the gateway stitches the internal
services together behind auth + deal scoping.
"""

from __future__ import annotations

from tests.portal.conftest import DEAL, auth_headers, token_for


def test_full_analyst_journey(bff) -> None:
    token = token_for(bff)
    h = auth_headers(token)

    # 1. upload a document
    up = bff.post(
        "/bff/documents",
        files={"file": ("annual.pdf", b"%PDF-1.4", "application/pdf")},
        headers={**h, "X-Deal-Id": DEAL},
    )
    assert up.status_code == 201, up.text
    assert up.json()["document_ulid"]

    # 2. set + patch the checklist
    bff.post(
        f"/bff/documents/{DEAL}/checklist", json={"types": ["annual_report", "interim"]}, headers=h
    )
    patched = bff.patch(
        f"/bff/documents/{DEAL}/checklist/interim",
        json={"status": "requested"},
        headers=h,
    )
    assert patched.json()["status"] == "requested"

    # 3. coverage reflects it
    cov = bff.get(f"/bff/documents/{DEAL}/coverage", headers=h).json()
    assert cov["counts"]["analysed"] >= 1

    # 4. start a run
    run = bff.post("/bff/agents/run", params={"deal_id": DEAL}, headers=h).json()
    assert run["status"] == "completed"

    # 5. build the output pack
    pack = bff.post("/bff/output/pack", params={"deal_id": DEAL}, headers=h).json()
    for key in ("one_page_pdf_url", "analysis_pack_pdf_url", "excel_url"):
        assert pack[key]

    # 6. simulator spec
    spec = bff.get(f"/bff/output/{DEAL}/simulator", params={"model": "dcf"}, headers=h).json()
    assert spec["recompute_endpoint"].endswith(f"/models/dcf?deal_id={DEAL}")

    # 7. flags
    flags = bff.get("/bff/flags", params={"deal_id": DEAL}, headers=h).json()
    assert isinstance(flags["flags"], list)

    # 8. submit feedback
    fb = bff.post(
        "/bff/feedback",
        json={
            "target_ulid": "01J0ADJ00000000000000AD01",
            "decision": "rejected",
            "rejection_reason": "judgment_disagreement",
            "reason": "Mis-classified.",
            "analyst_id": "analyst-7",
            "deal_id": DEAL,
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.0.0",
        },
        headers=h,
    )
    assert fb.status_code == 201

    # 9. audit trail reflects the activity
    events = bff.get("/bff/audit/events", params={"deal_id": DEAL}, headers=h).json()
    assert events["count"] >= 1

    # 10. provenance trace resolves
    trace = bff.get("/bff/audit/trace/01J0LI", params={"deal_id": DEAL}, headers=h).json()
    assert trace["entity_ulid"] == "01J0LI"


def test_excel_download_streams_bytes(bff) -> None:
    token = token_for(bff)
    h = auth_headers(token)
    # Run a model first so the cache has the run_id.
    dcf = bff.post("/bff/models/dcf", params={"deal_id": DEAL}, headers=h).json()
    run_id = dcf["run_id"]
    xl = bff.get(f"/bff/models/{run_id}/excel", headers=h)
    assert xl.status_code == 200
    assert xl.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert xl.content[:2] == b"PK"


def test_pdf_download_streams_bytes(bff) -> None:
    token = token_for(bff)
    h = auth_headers(token)
    bff.post("/bff/output/pack", params={"deal_id": DEAL}, headers=h)
    pdf = bff.get(f"/bff/output/{DEAL}/one_page.pdf", headers=h)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:4] == b"%PDF"


def test_graph_query_proxies_to_read_api(bff) -> None:
    token = token_for(bff)
    h = auth_headers(token)
    body = bff.get("/bff/graph", params={"deal_id": DEAL, "depth": 2}, headers=h).json()
    assert body["nodes"]
    assert body["edges"]
