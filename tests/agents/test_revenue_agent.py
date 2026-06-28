"""Revenue recognition specialist: related-party fixture -> flag (AGENTS_06).

AGENTS_06 success criteria:
- Revenue agent flags related-party revenue concentration on a Wirecard-style
  fixture.
- Every adjustment/flag carries ``source_refs[]`` with verbatim quotes.
"""

from __future__ import annotations

from fany_agents.specialists import RevenueRecognitionSpecialist

from tests.agents.conftest_agents06 import DOC_ULID, _li, _qualifies


def _related_party_fixture() -> dict:
    revenue_ulid = "01J0LI0000000000000000REV"
    footnote_ulid = "01J0FN0000000000000000001"
    return {
        "nodes": [
            _li(
                revenue_ulid,
                "Revenue",
                10_000_000.0,
                extra={"related_party_amount": 2_500_000.0, "prior_value": 8_000_000.0},
            ),
            _li(
                "01J0LI000000000000000CFA",
                "CashFlowFromOperatingActivities",
                2_000_000.0,
                statement_kind="cf",
                extra={"prior_value": 2_500_000.0},
            ),
            {
                "ulid": footnote_ulid,
                "label": "Footnote",
                "name": "Related-party revenue",
                "source_document_ulid": DOC_ULID,
                "page": 5,
                "extra": {
                    "text": "Revenue comprises EUR 2.5m from related parties in merchant acquiring."
                },
            },
        ],
        "edges": [
            _qualifies(
                revenue_ulid,
                footnote_ulid,
                "Revenue comprises EUR 2.5m from related parties in merchant acquiring.",
            )
        ],
    }


def _rule_related_party_flag() -> dict:
    return {
        "deal_id": "01J0DEAL000000000000000001",
        "target_ulid": "01J0LI0000000000000000REV",
        "rule_id": "cfi.revenue.related_party_concentration",
        "rule_version": "1.0.0",
        "category": "related_party_concentration",
        "materiality": "high",
        "confidence": 0.85,
        "recommended_verification": "confirm arm's length",
        "ifrs_ref": "IAS 24",
        "source_refs": ["01J0LI0000000000000000REV"],
    }


def test_revenue_agent_flags_related_party_concentration() -> None:
    agent = RevenueRecognitionSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000001",
        graph_slice=_related_party_fixture(),
        rule_adjustments=[],
        rule_flags=[_rule_related_party_flag()],
    )
    assert result.status == "ok"
    categories = {f.category for f in result.flags}
    assert "related_party_concentration" in categories
    flag = next(f for f in result.flags if f.category == "related_party_concentration")
    assert flag.materiality == "high"
    assert flag.ifrs_ref
    assert flag.recommended_verification
    # Verbatim quote carried through to source_refs (footnote ULID).
    assert "01J0FN0000000000000000001" in flag.source_refs
    assert "01J0LI0000000000000000REV" in flag.source_refs


def test_revenue_agent_adds_back_related_party_revenue() -> None:
    agent = RevenueRecognitionSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000002",
        graph_slice=_related_party_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    adj = [a for a in result.adjustments if a.ifrs_ref == "IAS 24"]
    assert adj, "expected a related-party revenue add-back"
    add_back = adj[0]
    assert add_back.delta_amount == -2_500_000.0
    assert add_back.confidence > 0.0
    assert add_back.source_refs


def test_revenue_agent_flags_cashflow_divergence() -> None:
    agent = RevenueRecognitionSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000003",
        graph_slice=_related_party_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    categories = {f.category for f in result.flags}
    assert "revenue_cashflow_divergence" in categories
    flag = next(f for f in result.flags if f.category == "revenue_cashflow_divergence")
    assert flag.ifrs_ref == "IFRS 15"
    assert flag.recommended_verification
    assert flag.source_refs


def test_every_flag_carries_source_refs() -> None:
    agent = RevenueRecognitionSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000004",
        graph_slice=_related_party_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    assert result.flags
    for flag in result.flags:
        assert flag.source_refs, f"flag {flag.category} has empty source_refs"
    for adj in result.adjustments:
        assert adj.source_refs, "adjustment has empty source_refs"
