"""SEC/ESMA ingest: a sample SEC letter -> >=1 candidate rule with provenance (AGENTS_04)."""

from __future__ import annotations

from fany_rules.rule import RuleSource, RuleStatus
from fany_rules.sec_esma import parse_esma_decision, parse_sec_letter

SEC_LETTER = """
Form 10-K for fiscal year ended December 31, 2023
Comment 1. We note that you recognised revenue upon shipment rather than upon
customer acceptance. Please tell us how you determined transfer of control
occurs upon shipment in accordance with ASC 606.

Comment 2. We note your goodwill balance increased significantly. Please
provide the impairment testing assumptions for each reporting unit.

Comment 3. We note a related party transaction that was not disclosed. Please
revise your disclosures.
"""


def test_sec_letter_yields_candidates_with_provenance() -> None:
    candidates = parse_sec_letter(
        SEC_LETTER,
        filing_id="0001193125-24-123456",
        source_url="https://www.sec.gov/comment/12345",
        accession_no="0001193125-24-123456",
    )
    assert len(candidates) >= 1
    for candidate in candidates:
        rule = candidate.rule
        # Candidates are always draft + SEC-sourced; never enter a release unreviewed.
        assert rule.status is RuleStatus.DRAFT
        assert rule.source is RuleSource.SEC
        assert rule.version == "0.1.0"
        assert rule.ifrs_ref == "SEC_COMMENT"
        assert rule.action.recommended_verification
        # Provenance captured for audit.
        prov = candidate.provenance
        assert prov["source"] == "sec"
        assert prov["filing_id"] == "0001193125-24-123456"
        assert prov["source_url"] == "https://www.sec.gov/comment/12345"
        assert "comment_number" in prov
        assert "ingested_ts" in prov


def test_sec_candidate_ids_are_stable_per_filing() -> None:
    first = parse_sec_letter(SEC_LETTER, filing_id="F123")
    second = parse_sec_letter(SEC_LETTER, filing_id="F123")
    assert [c.rule.id for c in first] == [c.rule.id for c in second]


def test_esma_decision_yields_candidates() -> None:
    text = (
        "The enforcement decision addresses Article 4 — revenue recognition "
        "policies that did not appropriately reflect transfer of control. "
        "Article 7 was also cited regarding related party disclosures."
    )
    candidates = parse_esma_decision(
        text,
        case_id="ESMA-2024-007",
        source_url="https://www.esma.eu/case/7",
        jurisdiction="DE",
    )
    assert len(candidates) >= 1
    for candidate in candidates:
        rule = candidate.rule
        assert rule.status is RuleStatus.DRAFT
        assert rule.source is RuleSource.ESMA
        assert rule.ifrs_ref.startswith("ESMA_ART_")
        assert candidate.provenance["case_id"] == "ESMA-2024-007"
        assert candidate.provenance["jurisdiction"] == "DE"


def test_empty_letter_yields_no_candidates() -> None:
    candidates = parse_sec_letter("no comments here", filing_id="EMPTY")
    assert candidates == []
