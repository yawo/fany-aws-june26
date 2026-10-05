"""Rule reachability (REVIEW_OPUS_OCT C4, M-Real gate #3).

Every canonical a rule or specialist matches must be one the IFRS normaliser
can emit, every ``line_item.extra`` key one extraction writes, and
``load_pack`` refuses a pack that breaks this, so it cannot regress. The
add-backs that turn reported into adjusted EBITDA (restructuring, impairment)
must actually fire on a parsed French mid-cap income statement.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fany_config.ifrs_vocabulary import emittable_canonicals
from fany_rules.pack import default_data_root, load_pack, unreachable_reasons

VOCAB = emittable_canonicals()


def test_every_cfi_rule_is_reachable() -> None:
    rules = load_pack(default_data_root() / "cfi")
    dead = {r.id: unreachable_reasons(r, VOCAB) for r in rules}
    assert {k: v for k, v in dead.items() if v} == {}
    assert len(rules) >= 70


def test_specialist_and_router_canonicals_are_emittable() -> None:
    from fany_agents.router.graph import CANONICAL_TO_SPECIALIST
    from fany_agents.specialists import (
        balance_sheet,
        expense,
        management,
        revenue,
        working_capital,
    )

    referenced: set[str] = set(CANONICAL_TO_SPECIALIST)
    for module in (balance_sheet, expense, management, revenue, working_capital):
        for name, value in vars(module).items():
            if name.endswith("_CANONICALS") and isinstance(value, set | frozenset):
                referenced |= set(value)
    assert referenced - VOCAB == set()


def test_load_pack_refuses_a_rule_that_can_never_fire(tmp_path: Path) -> None:
    (tmp_path / "dead.yml").write_text(
        """
id: test.dead
version: "1.0.0"
name: Dead rule
ifrs_ref: IAS 1
condition:
  op: and
  args:
    - op: line_item.matches_canonical
      canonical: [CFOTurnoverIndicator]
    - op: equals
      left: { op: line_item.extra, key: auditor_changed }
      right: true
action:
  type: flag
  category: governance_risk
  materiality: medium
  recommended_verification: x
source: cfi-base
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="CFOTurnoverIndicator") as err:
        load_pack(tmp_path)
    assert "auditor_changed" in str(err.value)


def test_llm_fallback_is_offered_the_full_vocabulary() -> None:
    from fany_graph.ifrs import IFRSNormaliser

    prompts: list[str] = []

    def llm(category: str, messages: list[dict[str, str]]) -> str:
        prompts.append(messages[-1]["content"])
        return "CANONICAL=NONE;CONF=0.0"

    IFRSNormaliser(llm_fallback=llm).normalise("Zzqx unmatched label", "FR", "pl")
    assert prompts
    assert all(
        name in prompts[0] for name in ("RestructuringExpense", "WarrantyProvisions", "EBITDA")
    )


#: A French mid-cap consolidated income statement, as Docling emits it.
FR_MIDCAP_PL = {
    "kind": "annual_report",
    "tables": [
        {
            "caption": "Compte de résultat consolidé (en milliers d'euros)",
            "page": 112,
            "rows": [
                ["", "Notes", "2023", "2022"],
                ["Chiffre d'affaires", "5.1", "412 518", "389 204"],
                ["Achats consommés", "", "(152 330)", "(141 008)"],
                ["Charges de personnel", "5.2", "(118 402)", "(110 917)"],
                ["Charges externes", "", "(61 225)", "(58 740)"],
                ["Dotations aux amortissements", "", "(21 870)", "(20 114)"],
                ["Coûts de restructuration", "5.4", "(7 950)", "–"],
                ["Dépréciation des écarts d'acquisition", "6.1", "(12 400)", "–"],
                ["Résultat opérationnel", "", "38 341", "58 425"],
                ["Coût de l'endettement financier net", "", "(4 102)", "(3 377)"],
                ["Résultat avant impôts", "", "34 239", "55 048"],
            ],
        }
    ],
}


def test_restructuring_and_impairment_add_backs_fire_on_a_french_midcap() -> None:
    from fany_graph.extraction.statement import parse_statement
    from fany_graph.ifrs import IFRSNormaliser
    from fany_rules.evaluator import Engine
    from fany_rules.store import InMemoryRuleStore

    items = parse_statement(
        FR_MIDCAP_PL, document_ulid="DOCFR", deal_id="D", jurisdiction="FR", ifrs=IFRSNormaliser()
    )
    nodes = [{**li.to_node(), "ulid": f"LI{i:02d}"} for i, li in enumerate(items)]
    by_label = {n["reported_label"]: n for n in nodes}
    assert by_label["Coûts de restructuration"]["canonical_ifrs"] == "RestructuringExpense"
    assert by_label["Coûts de restructuration"]["value"] == -7_950_000.0
    assert by_label["Chiffre d'affaires"]["period"] == "2023"

    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    store.create_release("1.0.0", [r.key for r in store.list_rules()], notes="t")
    store.activate_release("1.0.0")
    result = Engine(store).run("D", {"nodes": nodes, "edges": []})
    fired = {a.rule_id: a.delta_amount for a in result.adjustments}
    assert fired["cfi.expense.add_back.restructuring"] == 7_950_000.0
    assert fired["cfi.expense.add_back_goodwill_impairment"] == 12_400_000.0
    assert "cfi.expense.add_back.impairment" not in fired  # mutually exclusive
