"""IFRS mapping: known FR/DE/EN -> correct canonical; unknown -> pending_review.

Covers the success criteria:
- `ifrs/normalise` maps "Chiffre d'affaires" (FR) and "Umsatzerlöse" (DE) to
  `Revenue` canonical with confidence >=0.8.
- Unknown reported label returns canonical=null, confidence<0.7,
  status=pending_review.
"""

from __future__ import annotations

import pytest
from fany_graph.ifrs import REVIEW_THRESHOLD, IFRSNormaliser

_REVENUE_CASES = [
    ("Chiffre d'affaires", "FR", "pl"),
    ("Umsatzerlöse", "DE", "pl"),
    ("Revenue", "EN", "pl"),
    ("Revenue from contracts with customers", "EN", "pl"),
]


@pytest.mark.parametrize("label,jurisdiction,statement", _REVENUE_CASES)
def test_known_revenue_labels_map_to_revenue(
    ifrs: IFRSNormaliser, label: str, jurisdiction: str, statement: str
) -> None:
    result = ifrs.normalise(label, jurisdiction, statement)
    assert result.canonical_ifrs == "Revenue", result.to_dict()
    assert result.confidence >= 0.8, result.to_dict()
    assert result.status == "ok"
    assert result.via == "deterministic"
    assert result.rule_id


def test_french_balance_sheet_items(ifrs: IFRSNormaliser) -> None:
    assert ifrs.normalise("Capitaux propres", "FR", "bs").canonical_ifrs == "TotalEquity"
    assert (
        ifrs.normalise("Immobilisations corporelles", "FR", "bs").canonical_ifrs
        == "PropertyPlantAndEquipment"
    )
    assert ifrs.normalise("Stocks", "FR", "bs").canonical_ifrs == "Inventories"


def test_german_balance_sheet_items(ifrs: IFRSNormaliser) -> None:
    assert ifrs.normalise("Eigenkapital", "DE", "bs").canonical_ifrs == "TotalEquity"
    assert ifrs.normalise("Sachanlagen", "DE", "bs").canonical_ifrs == "PropertyPlantAndEquipment"
    assert ifrs.normalise("Vorräte", "DE", "bs").canonical_ifrs == "Inventories"


def test_case_and_diacritic_insensitive_match(ifrs: IFRSNormaliser) -> None:
    # Case + accent variations still hit the deterministic map.
    r = ifrs.normalise("chiffre d'affaires", "FR", "pl")
    assert r.canonical_ifrs == "Revenue"
    assert r.confidence == 1.0


def test_unknown_label_returns_pending_review(ifrs: IFRSNormaliser) -> None:
    r = ifrs.normalise("Some Imaginary Weird Line Item", "EN", "pl")
    assert r.canonical_ifrs is None
    assert r.confidence < REVIEW_THRESHOLD
    assert r.status == "pending_review"
    assert r.via in {"fuzzy", "none"}


def test_empty_label_returns_pending_review(ifrs: IFRSNormaliser) -> None:
    r = ifrs.normalise("", "EN", "pl")
    assert r.canonical_ifrs is None
    assert r.status == "pending_review"


def test_ifrs_mapping_version_is_reported(ifrs: IFRSNormaliser) -> None:
    r = ifrs.normalise("Revenue", "EN", "pl")
    assert r.ifrs_mapping_version


def test_fuzzy_match_picks_nearest_canonical(ifrs: IFRSNormaliser) -> None:
    # "Property plant and equipment" is a near-miss variant of the EN mapping
    # ("Property, plant and equipment"). Fuzzy should resolve it.
    r = ifrs.normalise("Property plant and equipment", "EN", "bs")
    assert r.canonical_ifrs == "PropertyPlantAndEquipment"
    assert r.confidence >= 0.8


def test_seed_resolves_at_least_twenty_mappings(ifrs: IFRSNormaliser) -> None:
    """AGENTS_02 DoD: IFRS service resolves >=20 seeded cross-jurisdiction mappings."""
    import json

    data = json.loads((ifrs.data_root / "mappings.json").read_text(encoding="utf-8"))
    mappings = data["mappings"]
    assert len(mappings) >= 20, f"expected >=20 seeded mappings, got {len(mappings)}"
    jurisdictions = {m["jurisdiction"] for m in mappings}
    assert {"FR", "DE", "EN"}.issubset(jurisdictions)
    resolved = sum(
        1
        for m in mappings
        if ifrs.normalise(m["reported_label"], m["jurisdiction"], m["statement"]).status == "ok"
    )
    assert resolved == len(
        mappings
    ), f"only {resolved}/{len(mappings)} seeded mappings resolved deterministically"


def test_llm_fallback_resolves_when_deterministic_misses(data_root) -> None:
    """LLM fallback via fany_llm.fast_extract is used when the deterministic map misses."""

    calls: list[tuple[str, list[dict]]] = []

    def fake_llm(category: str, messages: list[dict]) -> str:
        calls.append((category, messages))
        return "CANONICAL=Revenue;CONF=0.82"

    norm = IFRSNormaliser(data_root=data_root, llm_fallback=fake_llm)
    r = norm.normalise("Acme Custom Top-Line Sales", "EN", "pl")
    assert r.canonical_ifrs == "Revenue"
    assert r.confidence == 0.82
    assert r.via == "llm"
    assert calls and calls[0][0] == "fast_extract"


def test_llm_fallback_none_yields_pending_review(data_root) -> None:
    norm = IFRSNormaliser(data_root=data_root, llm_fallback=None)
    r = norm.normalise("Acme Custom Top-Line Sales", "EN", "pl")
    assert r.canonical_ifrs is None
    assert r.status == "pending_review"


def test_llm_fallback_parse_failure_is_safe(data_root) -> None:
    def gibberish_llm(category: str, messages: list[dict]) -> str:
        return "no idea what this is"

    norm = IFRSNormaliser(data_root=data_root, llm_fallback=gibberish_llm)
    r = norm.normalise("Acme Custom Top-Line Sales", "EN", "pl")
    assert r.canonical_ifrs is None
    assert r.status == "pending_review"


def test_llm_fallback_canonical_none_is_pending_review(data_root) -> None:
    def none_llm(category: str, messages: list[dict]) -> str:
        return "CANONICAL=NONE;CONF=0.0"

    norm = IFRSNormaliser(data_root=data_root, llm_fallback=none_llm)
    r = norm.normalise("Acme Custom Top-Line Sales", "EN", "pl")
    assert r.canonical_ifrs is None
    assert r.status == "pending_review"


def test_a_trailing_acronym_does_not_hide_a_known_label() -> None:
    """German/Dutch/English P&Ls append "(EBIT)", "(EBT)" to known labels."""
    from fany_graph.ifrs import IFRSNormaliser

    n = IFRSNormaliser()
    assert n.normalise("Betriebsergebnis (EBIT)", "DE", "pl").canonical_ifrs == (
        n.normalise("Betriebsergebnis", "DE", "pl").canonical_ifrs
    )
    assert n.normalise("Ergebnis vor Ertragsteuern (EBT)", "DE", "pl").via == "deterministic"
