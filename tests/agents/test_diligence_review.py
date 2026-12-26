"""DD Milestone 5: deal-scoped finding review (agents internal surface)."""

from __future__ import annotations

import copy

from fany_agents import create_app
from fany_config import DiligenceFinding, DiligenceResult, DiligenceSourceRef, SourceKind
from fastapi.testclient import TestClient

DEAL = "01J0DEAL000000000000000001"
OTHER_DEAL = "01J0DEAL000000000000000002"
RUN = "01J0RUN0000000000000000001"


def _seed(runner, *, with_refs: bool = True) -> str:
    finding = DiligenceFinding(
        deal_id=DEAL,
        run_id=RUN,
        title="Owner add-back",
        amount=-120_000.0,
        currency="EUR",
        rationale="generated rationale",
        source_refs=(
            [
                DiligenceSourceRef(
                    kind=SourceKind.DOCUMENT,
                    document_id="01J0DOC0000000000000000001",
                    page=12,
                )
            ]
            if with_refs
            else []
        ),
    )
    result = DiligenceResult(findings=[finding])
    state = runner.run_store.create(RUN, DEAL)
    runner.run_store.update(
        RUN, status="completed", diligence_result=result.model_dump(mode="json")
    )
    assert state.run_id == RUN
    return str(finding.id)


def _patch(client: TestClient, finding_id: str, body: dict, deal: str = DEAL):
    return client.patch(
        f"/deals/{deal}/runs/{RUN}/diligence/findings/{finding_id}", json=body
    )


def test_get_diligence_deal_scoped(runner) -> None:
    finding_id = _seed(runner)
    client = TestClient(create_app(runner=runner))
    resp = client.get(f"/deals/{DEAL}/runs/{RUN}/diligence")
    assert resp.status_code == 200, resp.text
    assert resp.json()["diligence_result"]["findings"][0]["id"] == finding_id
    # Wrong deal: run exists but is not this deal's — 404, no leak.
    assert client.get(f"/deals/{OTHER_DEAL}/runs/{RUN}/diligence").status_code == 404
    assert client.get(f"/deals/{DEAL}/runs/nope/diligence").status_code == 404


def test_legacy_run_without_diligence_404(runner) -> None:
    runner.run_store.create(RUN, DEAL)
    client = TestClient(create_app(runner=runner))
    assert client.get(f"/deals/{DEAL}/runs/{RUN}/diligence").status_code == 404


def test_review_patch_only_review_fields_change(runner) -> None:
    finding_id = _seed(runner)
    client = TestClient(create_app(runner=runner))
    before = client.get(f"/deals/{DEAL}/runs/{RUN}/diligence").json()["diligence_result"][
        "findings"
    ][0]
    resp = _patch(
        client,
        finding_id,
        {"status": "accepted", "reviewer": "user-1", "reviewer_note": "checked p.12"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["changed"] is True
    assert body["previous_status"] == "proposed"
    finding = body["finding"]
    assert finding["status"] == "accepted"
    assert finding["reviewer"] == "user-1"
    assert finding["reviewer_note"] == "checked p.12"
    assert finding["reviewed_at"]
    for field in ("amount", "currency", "source_refs", "rationale", "title", "price_destination"):
        assert finding[field] == before[field], field
    # Persisted in the run payload (single source of truth).
    detail = client.get(f"/agents/runs/{RUN}").json()
    assert detail["diligence_result"]["findings"][0]["status"] == "accepted"


def test_review_patch_rejects_generated_fact_edits(runner) -> None:
    finding_id = _seed(runner)
    client = TestClient(create_app(runner=runner))
    for extra in ({"amount": 1.0}, {"source_refs": []}, {"rationale": "x"}, {"title": "y"}):
        resp = _patch(
            client, finding_id, {"status": "accepted", "reviewer": "u", **extra}
        )
        assert resp.status_code == 422, (extra, resp.text)


def test_review_idempotent_and_note_semantics(runner) -> None:
    finding_id = _seed(runner)
    client = TestClient(create_app(runner=runner))
    first = _patch(
        client, finding_id, {"status": "in_review", "reviewer": "u1", "reviewer_note": "n1"}
    ).json()
    assert first["changed"] is True
    # Duplicate submission: no change, stamp untouched.
    dup = _patch(
        client, finding_id, {"status": "in_review", "reviewer": "u1", "reviewer_note": "n1"}
    ).json()
    assert dup["changed"] is False
    assert dup["finding"]["reviewed_at"] == first["finding"]["reviewed_at"]
    # Note omitted = keep; different reviewer re-asserting = change.
    kept = _patch(client, finding_id, {"status": "in_review", "reviewer": "u2"}).json()
    assert kept["changed"] is True
    assert kept["finding"]["reviewer_note"] == "n1"
    # Explicit null clears.
    cleared = _patch(
        client, finding_id, {"status": "in_review", "reviewer": "u2", "reviewer_note": None}
    ).json()
    assert cleared["changed"] is True
    assert cleared["finding"]["reviewer_note"] is None


def test_accepted_without_source_refs_422(runner) -> None:
    finding_id = _seed(runner, with_refs=False)
    client = TestClient(create_app(runner=runner))
    resp = _patch(
        client, finding_id, {"status": "accepted", "reviewer": "u1", "reviewer_note": "ok"}
    )
    assert resp.status_code == 422, resp.text
    # Nothing persisted.
    finding = client.get(f"/deals/{DEAL}/runs/{RUN}/diligence").json()["diligence_result"][
        "findings"
    ][0]
    assert finding["status"] == "proposed"


def test_unknown_finding_and_cross_deal_404(runner) -> None:
    finding_id = _seed(runner)
    client = TestClient(create_app(runner=runner))
    assert _patch(client, "01J0FIND000000000000000099", {"status": "accepted", "reviewer": "u"}).status_code == 404
    assert (
        _patch(client, finding_id, {"status": "accepted", "reviewer": "u"}, deal=OTHER_DEAL).status_code
        == 404
    )


def test_review_does_not_mutate_generated_payload_copy(runner) -> None:
    finding_id = _seed(runner)
    original = copy.deepcopy(runner.run_store.get(RUN).diligence_result)
    client = TestClient(create_app(runner=runner))
    _patch(client, finding_id, {"status": "rejected", "reviewer": "u1"})
    stored = runner.run_store.get(RUN).diligence_result
    assert stored != original
    assert original["findings"][0]["status"] == "proposed"
