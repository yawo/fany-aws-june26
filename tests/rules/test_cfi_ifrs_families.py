"""CFI rule-family coverage (FULL_REVIEW_1 E1).

The PRD's stated starting library is 60–80 rules; the v1 pack shipped 18. E1
prioritises IFRS 16 (lease capitalisation), IFRS 2 (share-based comp) + IAS 12
(deferred tax) because the PRD's expense-normalisation agent calls those out
explicitly. This test asserts the three prioritised families are now present
so the burn-down toward the PRD target is measurable + protected by CI.
"""

from __future__ import annotations

from collections import Counter

from fany_rules.pack import load_pack


def test_cfi_pack_loads_at_least_twenty_six_rules(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    assert len(rules) >= 26, f"expected >=26 CFI rules after E1 expansion, got {len(rules)}"


def test_cfi_pack_covers_ifrs16_lease_families(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    ifrs16 = [r for r in rules if r.ifrs_ref == "IFRS 16"]
    assert ifrs16, "expected IFRS 16 lease rules after E1"
    # Lease payments and lease interest sit below EBITDA under IFRS 16, so the
    # family flags the EBITDA uplift instead of "adding back" a below-EBITDA
    # line (REVIEW_OPUS_OCT C2/C4).
    assert any(r.action.type.value == "flag" for r in ifrs16)


def test_cfi_pack_covers_ifrs2_share_based_comp_families(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    ifrs2 = [r for r in rules if r.ifrs_ref == "IFRS 2"]
    assert ifrs2, "expected IFRS 2 share-based-comp rules after E1"
    # Equity-settled vs cash-settled coverage (PRD calls both out).
    rationales = " ".join(r.rationale.lower() for r in ifrs2)
    assert "cash-settled" in rationales or "cash" in rationales
    assert "equity-settled" in rationales or "equity" in rationales


def test_cfi_pack_covers_ias12_deferred_tax_families(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    ias12 = [r for r in rules if r.ifrs_ref == "IAS 12"]
    assert ias12, "expected IAS 12 deferred-tax rules after E1"
    # Tax is below EBITDA: IAS 12 rules flag, they never adjust EBITDA.
    assert all(r.action.type.value == "flag" for r in ias12)


def test_cfi_rule_refs_remain_unique(cfi_pack_dir) -> None:
    rules = load_pack(cfi_pack_dir)
    refs = [r.model_dump().get("cfi_ref") for r in rules if r.model_dump().get("cfi_ref")]
    counts = Counter(refs)
    dupes = {ref: n for ref, n in counts.items() if n > 1}
    assert not dupes, f"duplicate cfi_ref values after E1 expansion: {dupes}"
