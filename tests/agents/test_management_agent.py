"""Management integrity specialist: narrative/numbers mismatch -> flag (AGENTS_06).

AGENTS_06 success criteria:
- Management-integrity agent flags a narrative vs numbers inconsistency.
- Auditor change signal -> flag.
- Every adjustment/flag carries ``source_refs[]``.
"""

from __future__ import annotations

from fany_agents.specialists import ManagementIntegritySpecialist

from tests.agents.conftest_agents06 import DOC_ULID, _li, _qualifies


def _narrative_mismatch_fixture() -> dict:
    statement_ulid = "01J0MS0000000000000000001"
    revenue_ulid = "01J0LI0000000000000000REV"
    return {
        "nodes": [
            {
                "ulid": statement_ulid,
                "label": "ManagementStatement",
                "name": "Revenue grew 30%",
                "source_document_ulid": DOC_ULID,
                "page": 2,
                "extra": {"text": "We grew revenue 30% year on year driven by merchant acquiring."},
            },
            _li(
                revenue_ulid,
                "Revenue",
                10_400_000.0,
                extra={"prior_value": 10_000_000.0},  # reported growth 4%, claim 30%.
            ),
        ],
        "edges": [
            _qualifies(
                revenue_ulid,
                statement_ulid,
                "We grew revenue 30% year on year driven by merchant acquiring.",
            )
        ],
    }


def _auditor_change_fixture() -> dict:
    audit_fee_ulid = "01J0LI0000000000000000AF"
    footnote_ulid = "01J0FN000000000000000AUD"
    return {
        "nodes": [
            _li(
                audit_fee_ulid,
                "AuditFee",
                500_000.0,
                statement_kind="pl",
                extra={"auditor_changed": True},
            ),
            {
                "ulid": footnote_ulid,
                "label": "Footnote",
                "name": "Auditor change",
                "source_document_ulid": DOC_ULID,
                "page": 8,
                "extra": {
                    "text": "The auditor was changed during the period; the prior auditor raised going-concern."
                },
            },
        ],
        "edges": [
            _qualifies(
                audit_fee_ulid,
                footnote_ulid,
                "The auditor was changed during the period; the prior auditor raised going-concern.",
            )
        ],
    }


def test_management_agent_flags_narrative_numbers_mismatch() -> None:
    agent = ManagementIntegritySpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000001",
        graph_slice=_narrative_mismatch_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    flags = [f for f in result.flags if f.category == "narrative_numbers_inconsistency"]
    assert flags, "expected a narrative vs numbers inconsistency flag"
    flag = flags[0]
    assert flag.ifrs_ref == "ISA 560"
    assert flag.recommended_verification
    assert "01J0MS0000000000000000001" in flag.source_refs
    assert "01J0LI0000000000000000REV" in flag.source_refs


def test_management_agent_flags_auditor_change() -> None:
    agent = ManagementIntegritySpecialist()
    rule_flag = {
        "deal_id": "01J0DEAL000000000000000002",
        "target_ulid": "01J0LI0000000000000000AF",
        "rule_id": "cfi.management.auditor_change",
        "rule_version": "1.0.0",
        "category": "auditor_change",
        "materiality": "high",
        "confidence": 0.9,
        "recommended_verification": "review prior auditor",
        "ifrs_ref": "ISA 560",
        "source_refs": ["01J0LI0000000000000000AF"],
    }
    result = agent.run(
        deal_id="01J0DEAL000000000000000002",
        graph_slice=_auditor_change_fixture(),
        rule_adjustments=[],
        rule_flags=[rule_flag],
    )
    flags = [f for f in result.flags if f.category == "auditor_change"]
    assert flags
    flag = flags[0]
    assert flag.ifrs_ref == "ISA 560"
    assert flag.source_refs
    # The qualifying footnote is carried as a source_ref.
    assert "01J0FN000000000000000AUD" in flag.source_refs


def test_management_agent_no_firing_on_consistent_narrative() -> None:
    agent = ManagementIntegritySpecialist()
    statement_ulid = "01J0MS0000000000000000002"
    revenue_ulid = "01J0LI0000000000000000REV"
    graph = {
        "nodes": [
            {
                "ulid": statement_ulid,
                "label": "ManagementStatement",
                "name": "Revenue grew 4%",
                "source_document_ulid": DOC_ULID,
                "page": 2,
                "extra": {"text": "We grew revenue 4% year on year."},
            },
            _li(revenue_ulid, "Revenue", 10_400_000.0, extra={"prior_value": 10_000_000.0}),
        ],
        "edges": [_qualifies(revenue_ulid, statement_ulid, "We grew revenue 4% year on year.")],
    }
    result = agent.run(
        deal_id="01J0DEAL000000000000000003",
        graph_slice=graph,
        rule_adjustments=[],
        rule_flags=[],
    )
    assert result.status == "ok"
    categories = {f.category for f in result.flags}
    assert "narrative_numbers_inconsistency" not in categories
