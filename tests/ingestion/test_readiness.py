"""DD M6: data-room readiness assessor + open items.

Acceptance covered: readiness detects missing groups/periods, unknown
classification produces an open item, superseded/not-applicable handling,
deterministic open-item IDs, request-list ``open_items`` is additive.
"""

from __future__ import annotations

from fany_ingestion import create_app
from fany_ingestion.classifier import Classification
from fany_ingestion.extractor import ExtractionResult, TextBlock
from fany_ingestion.readiness import assess, build_open_items
from fastapi.testclient import TestClient


def _extraction() -> ExtractionResult:
    return ExtractionResult(text_blocks=[TextBlock(text="Annual Report", page=1)], pages=1)


def _ingest(registry, deal_id: str, content: bytes, kind: str = "annual_report", conf: float = 0.9):
    doc, _ = registry.ingest(
        filename=f"{kind}.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        deal_id=deal_id,
        classification=Classification(kind, conf, "rule" if conf else "fallback"),
        extraction=_extraction(),
    )
    return doc


def _label(registry, doc, **fields) -> None:
    registry.patch_metadata(doc.ulid, fields, actor="analyst-1")


def test_readiness_blocked_by_missing_groups_and_periods(registry) -> None:
    deal = registry.create_deal("client-1")
    registry.set_checklist(deal.ulid, ["annual_report", "audit_opinion", "interim"])
    report = registry.readiness(deal.ulid, periods=["FY2023", "FY2024"])
    assert report["readiness"] == "blocked"
    assert {g["group"] for g in report["groups"] if g["status"] == "missing"} == {
        "annual_report",
        "audit_opinion",
        "interim",
    }
    assert {(m["kind"], m["period"]) for m in report["missing_periods"]} == {
        ("annual_report", "FY2023"),
        ("annual_report", "FY2024"),
        ("audit_opinion", "FY2023"),
        ("audit_opinion", "FY2024"),
    }
    assert all(m["reason"] == "missing_document" for m in report["missing_periods"])
    titles = {item["title"] for item in report["open_items"]}
    assert "Missing annual_report document" in titles
    assert "Missing annual_report for FY2024" in titles


def test_missing_period_unknown_period_is_a_gap_not_a_guess(registry) -> None:
    deal = registry.create_deal("client-1")
    annual = _ingest(registry, deal.ulid, b"ar-2023")
    _label(registry, annual, reporting_period="FY2023")
    audit = _ingest(registry, deal.ulid, b"audit-unknown-period", kind="audit_opinion")
    _ingest(registry, deal.ulid, b"interim-1", kind="interim")

    report = registry.readiness(deal.ulid, periods=["FY2023", "FY2024"])
    gaps = {(m["kind"], m["period"]): m["reason"] for m in report["missing_periods"]}
    # FY2023 annual covered; FY2024 annual missing outright; the audit
    # opinion exists but its period is unknown, so both years gap.
    assert gaps == {
        ("annual_report", "FY2024"): "missing_document",
        ("audit_opinion", "FY2023"): "unknown_reporting_period",
        ("audit_opinion", "FY2024"): "unknown_reporting_period",
    }
    assert audit.reporting_period is None  # never guessed
    assert report["readiness"] == "blocked"


def test_readiness_ready_when_groups_and_periods_covered(registry) -> None:
    deal = registry.create_deal("client-1")
    for period in ("FY2023", "FY2024"):
        _label(
            registry, _ingest(registry, deal.ulid, f"ar-{period}".encode()), reporting_period=period
        )
        _label(
            registry,
            _ingest(registry, deal.ulid, f"audit-{period}".encode(), kind="audit_opinion"),
            reporting_period=period,
        )
    _ingest(registry, deal.ulid, b"interim-1", kind="interim")

    report = registry.readiness(deal.ulid, periods=["FY2023", "FY2024"])
    assert report["readiness"] == "ready"
    assert report["missing_periods"] == []
    assert report["unknown_classifications"] == []
    assert report["open_items"] == []
    # Reconciled is reported, not required.
    assert report["counts"]["reconciled"] == 0
    assert report["lifecycle_counts"]["extracted"] == 5


def test_unknown_classification_is_partial_with_open_item(registry) -> None:
    deal = registry.create_deal("client-1")
    for kind in ("annual_report", "audit_opinion", "interim"):
        doc = _ingest(registry, deal.ulid, f"doc-{kind}".encode(), kind=kind)
        _label(registry, doc, reporting_period="FY2023")
    mystery = _ingest(registry, deal.ulid, b"mystery", kind="other", conf=0.0)

    report = registry.readiness(deal.ulid, periods=["FY2023"])
    assert report["readiness"] == "partial"
    assert [u["document_ulid"] for u in report["unknown_classifications"]] == [mystery.ulid]
    assert report["lifecycle_counts"]["review_required"] == 1
    titles = {item["title"] for item in report["open_items"]}
    assert f"Classify document {mystery.ulid}" in titles

    # A reviewer correction resolves the unknown.
    _label(registry, mystery, corrected_kind="news")
    report = registry.readiness(deal.ulid, periods=["FY2023"])
    assert report["unknown_classifications"] == []


def test_not_applicable_excluded_and_full_dd_template(registry) -> None:
    deal = registry.create_deal("client-1")
    registry.set_checklist(
        deal.ulid,
        ["annual_report", "audit_opinion", "interim", "management_letter", "covenant_compliance"],
    )
    registry.patch_checklist(deal.ulid, "covenant_compliance", "not_applicable")
    for kind in ("annual_report", "audit_opinion", "interim"):
        _ingest(registry, deal.ulid, f"doc-{kind}".encode(), kind=kind)

    financial = registry.readiness(deal.ulid, template="financial_dd")
    assert financial["readiness"] == "ready"
    assert {g["group"] for g in financial["groups"]} == {
        "annual_report",
        "audit_opinion",
        "interim",
    }

    full = registry.readiness(deal.ulid, template="full_dd")
    groups = {g["group"]: g["status"] for g in full["groups"]}
    assert groups["covenant_compliance"] == "not_applicable"
    assert groups["management_letter"] == "missing"
    assert full["readiness"] == "blocked"
    assert not any("covenant" in item["title"] for item in full["open_items"])


def test_superseded_excluded_from_coverage_but_listed(registry) -> None:
    deal = registry.create_deal("client-1")
    old = _ingest(registry, deal.ulid, b"ar-old")
    _label(registry, old, reporting_period="FY2023")
    new = _ingest(registry, deal.ulid, b"ar-new")
    _label(registry, new, reporting_period="FY2024")
    _label(registry, old, superseded_by_ulid=new.ulid)
    for kind in ("audit_opinion", "interim"):
        doc = _ingest(registry, deal.ulid, f"doc-{kind}".encode(), kind=kind)
        _label(registry, doc, reporting_period="FY2023")
        doc2 = _ingest(registry, deal.ulid, f"doc2-{kind}".encode(), kind=kind)
        _label(registry, doc2, reporting_period="FY2024")

    report = registry.readiness(deal.ulid, periods=["FY2023", "FY2024"])
    annual_group = next(g for g in report["groups"] if g["group"] == "annual_report")
    assert annual_group["document_ulids"] == [new.ulid]
    # The superseded FY2023 annual report no longer covers FY2023.
    assert ("annual_report", "FY2023") in {
        (m["kind"], m["period"]) for m in report["missing_periods"]
    }
    assert report["superseded"] == [
        {
            "document_ulid": old.ulid,
            "superseded_by_ulid": new.ulid,
            "effective_kind": "annual_report",
        }
    ]
    assert report["counts"]["superseded"] == 1


def test_open_item_ids_are_stable(registry) -> None:
    deal = registry.create_deal("client-1")
    registry.set_checklist(deal.ulid, ["annual_report", "news"])
    first = registry.readiness(deal.ulid, periods=["FY2023"])
    second = registry.readiness(deal.ulid, periods=["FY2023"])
    assert [i["id"] for i in first["open_items"]] == [i["id"] for i in second["open_items"]]
    # Checklist gap outside the template still produces an open item.
    assert any(item["title"] == "Missing news document" for item in first["open_items"])
    for item in first["open_items"]:
        assert len(item["id"]) == 26
        assert item["status"] in ("open", "requested")
        assert "data_room" in item["blocking_workstreams"]


def test_assess_is_pure_and_validates_template() -> None:
    report = assess([], [], template="financial_dd", periods=["FY2023"], deal_id="deal-1")
    assert report["readiness"] == "blocked"
    assert report["deal_id"] == "deal-1"
    assert build_open_items([], [], deal_id="deal-1")
    try:
        assess([], [], template="bogus")
    except ValueError as exc:
        assert "unknown readiness template" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")


def test_readiness_endpoint_and_request_list_open_items(registry) -> None:
    deal = registry.create_deal("client-1")
    registry.set_checklist(deal.ulid, ["annual_report", "audit_opinion"])
    client = TestClient(create_app(registry=registry))

    resp = client.get(
        f"/documents/{deal.ulid}/readiness",
        params={"template": "full_dd", "periods": "FY2023,FY2024"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["readiness"] == "blocked"
    assert body["template"] == "full_dd"
    assert body["periods"] == ["FY2023", "FY2024"]
    assert body["open_items"]

    bad = client.get(f"/documents/{deal.ulid}/readiness", params={"template": "bogus"})
    assert bad.status_code == 400

    # Request list keeps items/text and gains open_items additively.
    request_list = client.get(f"/documents/{deal.ulid}/request-list").json()
    assert [i["kind"] for i in request_list["items"]] == ["annual_report", "audit_opinion"]
    assert "Document request list" in request_list["text"]
    assert any(
        item["title"] == "Missing annual_report document" for item in request_list["open_items"]
    )
