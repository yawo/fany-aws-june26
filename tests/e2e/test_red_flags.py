"""PRD red-flag coverage assertion (AGENTS_11 — M9 success criterion).

"PRD red-flag coverage — assert all four of these are surfaced:
  - Related-party transaction anomalies in merchant acquiring.
  - Revenue recognition inconsistencies (reported growth vs cash flow).
  - Third-party acquirer balance-sheet exposure under-disclosed.
  - Auditor footnote language deviating from standard confirmatory phrasing."

Each expected category must appear with a confidence + a recommended
verification step (the audit-trail "what to do next" the PRD red-flags report
requires). The per-category test asserts each one independently (no skip), so a
regression that drops a flag names the missing signal. The >=3/4 bar test below
is kept as the documented minimum that must always hold even if a future
fixture change temporarily suppresses one category.
"""

from __future__ import annotations

import pytest

from tests.e2e.conftest import DEAL_ID

pytestmark = pytest.mark.integration

#: The four PRD Wirecard red-flag categories mapped to the categories the
#: specialists emit. The hermetic Wirecard fixture carries a sharp
#: revenue-vs-cashflow divergence so ``revenue_cashflow_divergence`` surfaces
#: alongside the other three; the per-category test asserts all four. The
#: >=3/4 bar below is the documented minimum that must always hold.
EXPECTED_RED_FLAG_CATEGORIES = {
    "related_party_concentration",
    "revenue_cashflow_divergence",
    "off_balance_sheet",
    "auditor_language_deviation",
}


def _flag_categories(wirecard_run) -> set[str]:
    return {flag.category for flag in wirecard_run["adjusted_financials"].flags}


def _flag_for(wirecard_run, category: str):
    for flag in wirecard_run["adjusted_financials"].flags:
        if flag.category == category:
            return flag
    return None


def test_at_least_three_of_four_prd_red_flags_surfaced(wirecard_run) -> None:
    surfaced = _flag_categories(wirecard_run) & EXPECTED_RED_FLAG_CATEGORIES
    assert (
        len(surfaced) >= 3
    ), f"expected >=3 of 4 PRD red flags, got {len(surfaced)}: {sorted(surfaced)}"


@pytest.mark.parametrize("category", sorted(EXPECTED_RED_FLAG_CATEGORIES))
def test_each_prd_red_flag_category_is_self_describing(wirecard_run, category) -> None:
    """Each PRD flag carries a confidence + a verification step + target ULID.

    AGENTS_11 lists all four PRD red-flag categories as expected, and the
    Wirecard manifest (`data/datasets/wirecard/manifest.json`) lists all four.
    A demo that only surfaces 3 of 4 is the documented minimum, not the goal:
    the hermetic Wirecard fixture carries a sharp revenue-vs-cashflow
    divergence (revenue grew ~66% while operating cash flow fell), so all four
    categories must surface and each must be actionable (confidence in [0,1],
    non-empty recommended_verification, non-empty target_ulid — PRD red-flags
    report requirement).
    """
    flag = _flag_for(wirecard_run, category)
    assert flag is not None, f"{category} not surfaced in the Wirecard run"
    assert 0.0 <= flag.confidence <= 1.0
    assert (
        flag.recommended_verification
    ), f"{category} flag must carry a recommended verification step"
    assert flag.target_ulid, f"{category} flag must cite a target entity ULID"


def test_related_party_concentration_flag_cites_merchant_acquiring(wirecard_run) -> None:
    """PRD: related-party anomalies are specifically in merchant acquiring."""
    flag = _flag_for(wirecard_run, "related_party_concentration")
    assert flag is not None, "related_party_concentration flag not surfaced"
    # The verification text references the merchant-acquiring related-party
    # signal (IAS 24 / arm's-length / counterparty breakdown).
    assert flag.recommended_verification
    text = flag.recommended_verification.lower()
    assert "related" in text or "ias 24" in text or "arm" in text


def test_off_balance_sheet_flag_targets_disclosure_node(wirecard_run) -> None:
    """PRD: third-party acquirer exposure is a disclosure signal, not a P&L row."""
    flag = _flag_for(wirecard_run, "off_balance_sheet")
    assert flag is not None, "off_balance_sheet flag not surfaced"
    assert flag.target_ulid, "off_balance_sheet flag must cite the disclosure node"
    assert flag.recommended_verification
    text = flag.recommended_verification.lower()
    assert "ifrs 7" in text or "ias 37" in text or "balance sheet" in text


def test_auditor_language_deviation_flag_has_reasoning(wirecard_run) -> None:
    """PRD: auditor footnote language deviating from standard phrasing."""
    flag = _flag_for(wirecard_run, "auditor_language_deviation")
    assert flag is not None, "auditor_language_deviation flag not surfaced"
    assert flag.recommended_verification
    text = flag.recommended_verification.lower()
    assert "auditor" in text or "isa 560" in text or "going-concern" in text


def test_red_flags_carry_audit_source_refs(wirecard_run) -> None:
    """Every surfaced PRD flag cites its evidence (audit-trail defensible)."""
    flags = [
        flag
        for flag in wirecard_run["adjusted_financials"].flags
        if flag.category in EXPECTED_RED_FLAG_CATEGORIES
    ]
    assert flags, "no PRD red flags surfaced"
    for flag in flags:
        assert flag.source_refs, f"{flag.category} flag has empty source_refs"


def test_red_flags_are_in_the_audit_trail(wirecard_run) -> None:
    """Surfaced flags produce agent.completed audit rows (EU AI Act trail)."""
    store = wirecard_run["audit_store"]
    agent_completed = [
        event
        for event in store.list_events(deal_id=DEAL_ID, limit=10_000)
        if event.event.value == "agent.completed"
    ]
    assert agent_completed, "expected agent.completed audit rows for the red flags"
