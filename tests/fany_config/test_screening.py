"""test_screening: screening-mode policy (AGENTS_24)."""

from __future__ import annotations

from fany_config import SCREENING_DOC_CAP, DealMode, ScreeningPolicy


def test_screening_caps_and_downshifts() -> None:
    p = ScreeningPolicy(DealMode.SCREENING)
    assert p.is_screening
    assert p.max_documents == SCREENING_DOC_CAP
    assert p.llm_category == "fast_extract"
    assert p.run_financial_models is False
    assert p.deal_credit_fraction == 0.1


def test_full_is_uncapped_and_full_tier() -> None:
    p = ScreeningPolicy(DealMode.FULL)
    assert not p.is_screening
    assert p.max_documents is None
    assert p.llm_category == "judgment"
    assert p.run_financial_models is True
    assert p.deal_credit_fraction == 1.0


def test_cap_documents_trims_only_in_screening() -> None:
    docs = [f"d{i}" for i in range(25)]
    assert ScreeningPolicy(DealMode.SCREENING).cap_documents(docs) == docs[:SCREENING_DOC_CAP]
    assert ScreeningPolicy(DealMode.FULL).cap_documents(docs) == docs
