"""DD §13 end-to-end financial DD acceptance scenario (SYNTHETIC, hermetic).

One synthetic fixture data room driven through the real components:
ingestion registry (SQLite + in-memory encrypted storage) -> agents runner
(deterministic stub specialist, the existing test double) -> reconciliation
feed from stored extraction payloads -> portal BFF review endpoint wired to
the real agents API and audit API in-process (httpx MockTransport dispatch
only; no service logic is stubbed) -> simulated restart -> report section.

Restart honesty: Postgres is not available hermetically, so "restart" is a
fresh ``RunStore`` rehydrated from the JSON-serialized ``RunState.to_dict()``
payload through the same ``_run_state_from_payload`` the Postgres store uses
after fetching the row. The DB row fetch itself is not exercised and the
checklist item is ticked only for this payload-rehydration proof, with the
Postgres path still recorded as infra-gated elsewhere.

Fixture: ``synthetic-e2e-v1`` (statement + supporting schedule + one
deliberately missing expected document, seeded tie-out difference +250).
"""

from __future__ import annotations

import json
import os
from typing import Any

os.environ.setdefault("FANY_ENV", "dev")  # portal dev-token mint (test only)

import httpx
from fany_agents.api import create_app as create_agents_app
from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_agents.harness.checkpointer import build_sqlite_checkpointer
from fany_agents.harness.state import RunStore, _run_state_from_payload
from fany_agents.router import InMemorySpecialistRegistry
from fany_audit import InMemoryAuditStore
from fany_audit.api import create_app as create_audit_app
from fany_ingestion.classifier import Classification
from fany_ingestion.events import NullEventPublisher
from fany_ingestion.extractor import ExtractionResult, TextBlock, extract
from fany_ingestion.models import Base
from fany_ingestion.registry import DocumentRegistry
from fany_ingestion.storage import InMemoryStorage
from fany_output.diligence_section import build_diligence_section
from fany_portal import create_app as create_portal_app
from fany_portal.clients import AgentsClient, AuditClient
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from tests.agents.conftest import StubSpecialist
from tests.diligence.evaluation import synthetic_fixtures as fx
from tests.portal.conftest import auth_headers, token_for

RUN_ID = fx.RUN
DILIGENCE = {
    "workflow": "financial_dd",
    "workstreams": ["data_room", "financial_dd"],
    "context": {"currency": "EUR", "periods": ["2024-11", "2024-12"], "deal_multiple": 8.0},
}


def _dispatch(app: Any) -> Any:
    """httpx MockTransport handler dispatching to a real in-process app."""
    client = TestClient(app)

    def handler(request: httpx.Request) -> httpx.Response:
        response = client.request(
            request.method,
            request.url.path,
            content=request.content,
            headers={"content-type": request.headers.get("content-type", "application/json")},
        )
        return httpx.Response(
            response.status_code,
            content=response.content,
            headers={"content-type": response.headers.get("content-type", "application/json")},
        )

    return handler


def _portal(runner: AgentsRunner, audit_store: InMemoryAuditStore) -> TestClient:
    return TestClient(
        create_portal_app(
            agents=AgentsClient(
                "http://agents", transport=httpx.MockTransport(_dispatch(create_agents_app(runner)))
            ),
            audit=AuditClient(
                "http://audit",
                transport=httpx.MockTransport(
                    _dispatch(create_audit_app(store=audit_store))
                ),
            ),
        )
    )


def test_e2e_financial_dd_acceptance_scenario() -> None:
    # -- 1. Deal + fixture data room: statement, schedule, missing document.
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    storage = InMemoryStorage()
    registry = DocumentRegistry(
        engine=engine,
        storage=storage,
        encryption_key="synthetic-eval-key-not-a-secret",
        events=NullEventPublisher(),
    )
    deal = registry.create_deal("synthetic-client")
    registry.set_checklist(deal.ulid, ["annual_report", "audit_opinion", "interim"])
    registry.patch_checklist(deal.ulid, "audit_opinion", "requested")  # deliberately missing

    statement_bytes = b"SYNTHETIC annual report FY2024 Project Synthetic"
    statement, created = registry.ingest(
        filename="synthetic_annual_report.pdf",
        content=statement_bytes,
        mime="application/pdf",
        client_id="synthetic-client",
        deal_id=deal.ulid,
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=ExtractionResult(
            text_blocks=[TextBlock(text="SYNTHETIC EBITDA note", page=7)], pages=1
        ),
    )
    assert created
    registry.patch_metadata(
        statement.ulid,
        {"reporting_period": "FY2024", "entity_name": "Synthetic HoldCo"},
        actor="analyst-1",
    )

    schedule_bytes = fx.synthetic_tb_bytes(fx.TB_UNBALANCED)  # seeded +250 tie-out
    schedule, created = registry.ingest(
        filename="synthetic_tb.xlsx",
        content=schedule_bytes,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        client_id="synthetic-client",
        deal_id=deal.ulid,
        classification=Classification("interim", 0.9, "rule"),
        extraction=extract(schedule_bytes, "synthetic_tb.xlsx"),
    )
    assert created
    registry.patch_metadata(
        schedule.ulid,
        {"reporting_period": "FY2024", "entity_name": "Synthetic HoldCo"},
        actor="analyst-1",
    )

    # -- 2. Encrypted/stored once; inventory received; missing = open request.
    sealed = storage.get(statement.storage_key)
    assert sealed != statement_bytes and statement_bytes not in sealed
    assert registry.decrypted_blob(statement.ulid) == statement_bytes
    keys_before = set(storage._store)
    duplicate, created_again = registry.ingest(
        filename="synthetic_tb_copy.xlsx",
        content=schedule_bytes,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        client_id="synthetic-client",
        deal_id=deal.ulid,
        classification=Classification("interim", 0.9, "rule"),
        extraction=extract(schedule_bytes, "synthetic_tb.xlsx"),
    )
    assert created_again is False and duplicate.ulid == schedule.ulid
    assert set(storage._store) == keys_before  # stored once, content-hash idempotent

    readiness = registry.readiness(deal.ulid, periods=["FY2024"])
    groups = {g["group"]: g["status"] for g in readiness["groups"]}
    assert groups == {"annual_report": "present", "audit_opinion": "missing", "interim": "present"}
    missing_items = [
        i for i in readiness["open_items"] if i["title"] == "Missing audit_opinion document"
    ]
    assert len(missing_items) == 1 and missing_items[0]["status"] == "requested"
    assert readiness["lifecycle_counts"]["extracted"] == 2

    # -- 3. financial_dd run: run ID + context snapshot captured.
    graph = {
        "nodes": [
            {"ulid": statement.ulid, "label": "SourceDocument"},
            {
                "ulid": fx.LINE_ITEM,
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "reported_label": "Revenue",
                "value": 5_000_000.0,
                "currency": "EUR",
                "period": "2024",
                "statement_kind": "pl",
                "ifrs_confidence": 1.0,
                "source_document_ulid": statement.ulid,
                "page": 7,
            },
            {
                "ulid": "01J0AA0000000000000000EBDA",
                "label": "LineItem",
                "canonical_ifrs": "EBITDA",
                "reported_label": "EBITDA",
                "value": 1_000_000.0,
                "currency": "EUR",
                "period": "2024",
                "statement_kind": "pl",
                "ifrs_confidence": 1.0,
                "source_document_ulid": statement.ulid,
                "page": 7,
            },
        ],
        "edges": [],
    }

    def loader(deal_id: str) -> list[dict[str, Any]]:
        assert deal_id == deal.ulid
        return [
            {
                "document_id": schedule.ulid,
                "filename": "synthetic_tb.xlsx",
                "extraction": registry.extraction_payload(schedule.ulid),
            }
        ]

    store = RunStore()
    specialist_registry = InMemorySpecialistRegistry()
    specialist_registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    runner = AgentsRunner(
        registry=specialist_registry,
        run_store=store,
        audit_bus=CapturingAuditBus(),
        checkpointer=build_sqlite_checkpointer(),
        reconciliation_loader=loader,
    )
    state = runner.start_run(
        deal.ulid,
        graph_slice=graph,
        rule_adjustments=[],
        rule_flags=[],
        run_id=RUN_ID,
        diligence=DILIGENCE,
    )
    assert state.status == "completed" and state.run_id == RUN_ID
    assert state.diligence_request is not None
    assert state.diligence_request["workflow"] == "financial_dd"
    assert state.diligence_request["context"]["deal_multiple"] == 8.0
    assert state.diligence_request["context"]["periods"] == ["2024-11", "2024-12"]
    result = state.diligence_result
    assert result is not None
    stages = {s["workstream"]: s["status"] for s in result["stages"]}
    assert stages == {"data_room": "partial", "financial_dd": "complete"}

    # -- 4. Provenance to workbook location; seeded tie-out exception reported.
    recon = result["reconciliation_assessment"]
    assert recon["reliability"] == "low" and recon["conditional"] is True
    assert recon["missing_periods"] == ["2024-11"]
    assert all(r["document_id"] == schedule.ulid for r in recon["records"])
    assert all(r["sheet"] == "TB" and r["cell_range"] for r in recon["records"])
    tie_out = next(c for c in recon["checks"] if c["kind"] == "tb_debit_credit")
    assert tie_out["status"] == "fail"
    assert (tie_out["left"], tie_out["right"], tie_out["difference"]) == ("1750", "1500", "250")
    recon_finding = next(f for f in result["findings"] if f["category"] == "reconciliation")
    assert recon_finding["amount"] == 250.0 and recon_finding["status"] == "proposed"
    assert recon_finding["source_refs"][0]["document_id"] == schedule.ulid
    assert recon_finding["source_refs"][0]["sheet"] == "TB"
    assert recon_finding["source_refs"][0]["cell_range"]
    assert result["conclusion_status"] == "partial"  # capped by low reliability

    # -- 5. Findings derive from AdjustedFinancials; bridge unchanged.
    adjusted = state.adjusted_financials
    assert adjusted is not None and len(adjusted["adjustments"]) == 1
    adjustment = adjusted["adjustments"][0]
    assert adjusted["reported"]["ebitda"] + adjustment["delta_amount"] == (
        adjusted["adjusted"]["ebitda"]
    )
    finding = next(f for f in result["findings"] if f["related_adjustment_ulids"])
    assert finding["related_adjustment_ulids"] == [adjustment["ulid"]]
    assert finding["amount"] == adjustment["delta_amount"]
    assert finding["price_impact_amount"] == adjustment["delta_amount"] * 8.0
    assert finding["source_refs"][0]["document_id"] == statement.ulid
    assert finding["source_refs"][0]["page"] == 7
    adjusted_before_review = json.dumps(adjusted, sort_keys=True)

    # -- 6. Review through the deal-scoped BFF endpoint; audit trail records it.
    audit_store = InMemoryAuditStore()
    portal = _portal(runner, audit_store)
    token = token_for(portal, user_id="analyst-1", deal_ids=[deal.ulid])
    review_url = f"/bff/deals/{deal.ulid}/runs/{RUN_ID}/diligence/findings/{finding['id']}"
    resp = portal.patch(
        review_url,
        json={"status": "accepted", "reviewer_note": "SYNTHETIC schedule checked"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["changed"] is True
    assert resp.json()["previous_status"] == "proposed"
    assert resp.json()["finding"]["reviewer"] == "analyst-1"  # stamped from principal
    events = audit_store.list_events(deal_id=deal.ulid)
    review_events = [e for e in events if e.event.value == "diligence.finding_reviewed"]
    assert len(review_events) == 1
    event = review_events[0]
    assert event.actor == "analyst-1"
    assert event.extra["run_id"] == RUN_ID
    assert event.extra["finding_id"] == finding["id"]
    assert event.extra["previous_status"] == "proposed"
    assert event.extra["new_status"] == "accepted"
    assert statement.ulid in event.source_refs
    # Review never edits generated facts or the bridge.
    assert json.dumps(store.get(RUN_ID).adjusted_financials, sort_keys=True) == (
        adjusted_before_review
    )

    # -- 7. Restart: fresh store rehydrated from the persisted payload.
    persisted_payload = json.loads(json.dumps(store.get(RUN_ID).to_dict()))
    fresh_store = RunStore()
    rehydrated = _run_state_from_payload(persisted_payload)
    fresh_store.create(RUN_ID, deal.ulid)
    fresh_store.update(
        RUN_ID,
        status=rehydrated.status,
        adjusted_financials=rehydrated.adjusted_financials,
        confidence=rehydrated.confidence,
        diligence_request=rehydrated.diligence_request,
        diligence_result=rehydrated.diligence_result,
        transitions=rehydrated.transitions,
    )
    reloaded = fresh_store.get(RUN_ID)
    assert reloaded is not None and reloaded.diligence_result is not None
    reloaded_finding = next(
        f for f in reloaded.diligence_result["findings"] if f["id"] == finding["id"]
    )
    assert reloaded_finding["status"] == "accepted"
    assert reloaded_finding["reviewer"] == "analyst-1"
    assert reloaded_finding["source_refs"][0]["page"] == 7
    assert {s["workstream"] for s in reloaded.diligence_result["stages"]} == {
        "data_room",
        "financial_dd",
    }

    # -- 8. Report after restart: reviewed finding + citation render, missing
    #       evidence disclosed, no unsupported claim presented as verified.
    section = build_diligence_section(reloaded.diligence_result)
    assert section.conclusion_status == "partial"
    assert section.reliability == "low" and section.conditional is True
    accepted_row = next(r for r in section.findings if r.finding_id == finding["id"])
    assert accepted_row.status == "accepted"
    assert accepted_row.eligible_as_conclusion is True
    assert accepted_row.amount == adjustment["delta_amount"]
    assert any("p.7" in c for c in accepted_row.citations)
    recon_row = next(r for r in section.findings if r.category == "reconciliation")
    assert recon_row.status == "proposed" and recon_row.eligible_as_conclusion is False
    assert any("TB!" in c for c in recon_row.citations)
    open_titles = " ".join(item.title for item in section.open_items)
    assert "tb_debit_credit" in open_titles
    assert "missing_period:2024-11" in open_titles
    for row in section.findings:
        if row.amount is not None:
            assert row.citations, row.title
    # The missing audit opinion remains disclosed in readiness after restart.
    readiness_after = registry.readiness(deal.ulid, periods=["FY2024"])
    assert any(
        i["title"] == "Missing audit_opinion document" for i in readiness_after["open_items"]
    )

    # -- 9. Cross-tenant access denied (BFF 403; store refuses wrong deal).
    other_token = token_for(portal, user_id="mallory", client_id="other-client", deal_ids=[fx.DEAL])
    resp = portal.get(
        f"/bff/deals/{deal.ulid}/runs/{RUN_ID}/diligence", headers=auth_headers(other_token)
    )
    assert resp.status_code == 403, resp.text
    resp = portal.patch(
        review_url, json={"status": "rejected"}, headers=auth_headers(other_token)
    )
    assert resp.status_code == 403, resp.text
    assert (
        fresh_store.apply_diligence_review(
            deal_id=fx.DEAL,
            run_id=RUN_ID,
            finding_id=finding["id"],
            status="rejected",
            reviewer="mallory",
        )
        is None
    )

    # -- 10. Idempotent repeat: duplicate review appends no audit; repeating
    #        the run request creates no duplicate findings/adjustments.
    restarted_runner = AgentsRunner(
        registry=specialist_registry,
        run_store=fresh_store,
        audit_bus=CapturingAuditBus(),
        checkpointer=build_sqlite_checkpointer(),
        reconciliation_loader=loader,
    )
    portal_after = _portal(restarted_runner, audit_store)
    token_after = token_for(portal_after, user_id="analyst-1", deal_ids=[deal.ulid])
    resp = portal_after.patch(
        review_url,
        json={"status": "accepted", "reviewer_note": "SYNTHETIC schedule checked"},
        headers=auth_headers(token_after),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["changed"] is False
    assert (
        len(
            [
                e
                for e in audit_store.list_events(deal_id=deal.ulid)
                if e.event.value == "diligence.finding_reviewed"
            ]
        )
        == 1
    )

    findings_before = len(reloaded.diligence_result["findings"])
    repeated = restarted_runner.start_run(
        deal.ulid,
        graph_slice=graph,
        rule_adjustments=[],
        rule_flags=[],
        run_id=RUN_ID,
        diligence=DILIGENCE,
    )
    assert repeated.diligence_result is not None
    assert len(repeated.diligence_result["findings"]) == findings_before
    assert len({f["id"] for f in repeated.diligence_result["findings"]}) == findings_before
    assert len(repeated.adjusted_financials["adjustments"]) == 1
    repeated_recon = next(
        f for f in repeated.diligence_result["findings"] if f["category"] == "reconciliation"
    )
    assert repeated_recon["id"] == recon_finding["id"]  # deterministic, no duplicate
