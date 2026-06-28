"""Expense normalisation specialist (AGENTS_06).

Detection focus (PRD Layer 3 table): one-off items, D&A policy, lease
capitalisation (IFRS 16), R&D capitalisation vs expensing.

The specialist:
- **aggregates** the rule outputs (AGENTS_04) that add back one-off / disposal /
  impairment / restructuring / stock-comp / R&D / fair-value expenses, turning
  each rule adjustment into an evidence-backed specialist adjustment that cites
  the graph entity ULID + verbatim quote;
- **adds specialist-only judgment** the rules cannot express: an IFRS 16 lease
  capitalisation consistency check (RightOfUseAsset vs LeaseLiability mismatch
  signals an off-balance-sheet exposure) and an R&D capitalisation-vs-expensing
  policy flag when a capitalised-development line item grows faster than R&D
  expense (an earnings-management signal).

Uses ``fany_llm`` with the PRD routing strategy: ``judgment`` for the lease /
R&D policy reasoning; ``critical_flag`` is not used here (expense
normalisation is not the highest-stakes flag surface).
"""

from __future__ import annotations

from typing import Any

from fany_agents.protocol import Adjustment, Flag
from fany_agents.specialists.base import (
    BaseSpecialist,
    line_items,
    node_extra,
    node_value,
    quote,
    related_nodes,
    source_refs,
)

#: Canonical IFRS names this specialist normalises.
_EXPENSE_CANONICALS = {
    "OperatingExpense",
    "AdminExpense",
    "OtherExpense",
    "CostOfSales",
    "ResearchAndDevelopment",
    "DepreciationAndAmortisation",
}

#: Rule ids whose adjustments fall in this specialist's domain (one-off + add-backs).
_OWNED_RULE_PREFIX = "cfi.expense.add_back"

#: Lease capitalisation line items (IFRS 16).
_ROU_CANONICALS = {"RightOfUseAssets", "RightOfUseAsset"}
_LEASE_LIABILITY_CANONICALS = {
    "CurrentLeaseLiabilities",
    "NonCurrentLeaseLiabilities",
    "LeaseLiability",
}

#: R&D capitalisation vs expensing divergence threshold.
_RD_CAP_GROWTH_THRESHOLD = 0.25


class ExpenseNormalisationSpecialist(BaseSpecialist):
    """Expense normalisation: one-offs, D&A, IFRS 16 leases, R&D cap vs exp."""

    name = "expense"
    ifrs_domain = "IAS 1.99"

    def analyse(
        self,
        *,
        deal_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]],
        rule_flags: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> tuple[list[Adjustment], list[Flag], float]:
        adjustments: list[Adjustment] = []
        flags: list[Flag] = []

        # 1. Aggregate rule add-back adjustments in this specialist's domain,
        #    enriching each with the verbatim footnote/MD&A quote that qualifies
        #    the expense (so the red-flags report carries evidence).
        for rule_adj in rule_adjustments:
            rule_id = str(rule_adj.get("rule_id", ""))
            if not rule_id.startswith(_OWNED_RULE_PREFIX):
                continue
            line_item_ulid = str(rule_adj.get("line_item_ulid", ""))
            evidence_quote = self._evidence_quote(graph_slice, line_item_ulid)
            rationale = str(rule_adj.get("rationale") or "")
            if evidence_quote:
                rationale = f'{rationale}. Evidence: "{evidence_quote}"'
            adjustments.append(
                Adjustment(
                    line_item_ulid=line_item_ulid,
                    delta_amount=float(rule_adj.get("delta_amount", 0.0)),
                    rationale=rationale,
                    confidence=float(rule_adj.get("confidence", 0.9)),
                    ifrs_ref=str(rule_adj.get("ifrs_ref") or self.ifrs_domain),
                    rule_id=rule_id,
                    rule_version=rule_adj.get("rule_version"),
                    source_refs=source_refs(
                        line_item_ulid,
                        *self._linked_quotes(graph_slice, line_item_ulid),
                    ),
                    impact_estimate=rule_adj.get("impact_estimate"),
                )
            )

        # 2. Specialist-only: IFRS 16 lease capitalisation consistency flag.
        lease_flag = self._lease_capitalisation_flag(graph_slice)
        if lease_flag is not None:
            flags.append(lease_flag)

        # 3. Specialist-only: R&D capitalisation vs expensing policy flag.
        rd_flag = self._rd_capitalisation_flag(graph_slice)
        if rd_flag is not None:
            flags.append(rd_flag)

        confidence = self._confidence(adjustments, flags, rule_adjustments)
        return adjustments, flags, confidence

    # ----------------------------------------------------------- helpers
    def _evidence_quote(self, graph_slice: dict[str, Any], target_ulid: str) -> str:
        for relation in ("QUALIFIES", "EXPLAINS", "REFERS_TO"):
            for linked in related_nodes(graph_slice, target_ulid, edge_type=relation):
                text = self._node_text(linked)
                if text:
                    return quote(text)
        return ""

    @staticmethod
    def _linked_quotes(graph_slice: dict[str, Any], target_ulid: str) -> list[str]:
        out: list[str] = []
        for relation in ("QUALIFIES", "EXPLAINS", "REFERS_TO", "CONTRADICTS"):
            for linked in related_nodes(
                graph_slice, target_ulid, edge_type=relation, direction="both"
            ):
                out.append(str(linked.get("ulid", "")))
        return out

    @staticmethod
    def _node_text(node: dict[str, Any]) -> str:
        extra = node.get("extra") or {}
        if isinstance(extra, dict) and extra.get("text"):
            return str(extra["text"])
        return str(node.get("name") or "")

    def _lease_capitalisation_flag(self, graph_slice: dict[str, Any]) -> Flag | None:
        """Flag an IFRS 16 ROU asset / lease liability mismatch.

        A RightOfUseAsset present without a matching lease liability (or vice
        versa) signals an off-balance-sheet exposure that the off-balance rule
        may have missed. Uses ``judgment`` to reason about the mismatch.
        """
        rou = [n for n in line_items(graph_slice) if n.get("canonical_ifrs") in _ROU_CANONICALS]
        liabilities = [
            n
            for n in line_items(graph_slice)
            if n.get("canonical_ifrs") in _LEASE_LIABILITY_CANONICALS
        ]
        if not rou and not liabilities:
            return None
        rou_total = sum(v for n in rou if (v := node_value(n)) is not None)
        liab_total = sum(v for n in liabilities if (v := node_value(n)) is not None)
        if rou_total == 0 and liab_total == 0:
            return None
        # Mismatch: ROU asset present without lease liability (off-balance risk).
        mismatch = (rou_total > 0) != (liab_total > 0)
        if not mismatch:
            return None
        target_ulid = str(rou[0].get("ulid", "")) if rou else str(liabilities[0].get("ulid", ""))
        self.judge(
            category=self.judgment_category,
            prompt=(
                f"IFRS 16: RightOfUseAsset={rou_total}, LeaseLiability={liab_total}. "
                "Assess off-balance-sheet exposure. Reply "
                "RISK=<low|medium|high>;RATIONALE=<one sentence>."
            ),
        )
        return Flag(
            target_ulid=target_ulid,
            category="lease_capitalisation_inconsistency",
            materiality="medium",
            confidence=0.75,
            recommended_verification=(
                "Reconcile IFRS 16 right-of-use assets vs lease liabilities; "
                "confirm no operating leases remain off-balance-sheet (IFRS 16)."
            ),
            ifrs_ref="IFRS 16",
            source_refs=source_refs(target_ulid),
        )

    def _rd_capitalisation_flag(self, graph_slice: dict[str, Any]) -> Flag | None:
        """Flag R&D capitalisation growing faster than R&D expense.

        Capitalised development costs growing materially faster than R&D expense
        is an earnings-management signal (capitalising costs that should be
        expensed). Uses ``judgment`` to reason about the policy.
        """
        rd_expense = next(
            (
                n
                for n in line_items(graph_slice)
                if n.get("canonical_ifrs") == "ResearchAndDevelopment"
            ),
            None,
        )
        capitalised = next(
            (
                n
                for n in line_items(graph_slice)
                if n.get("canonical_ifrs") == "CapitalisedDevelopmentCosts"
            ),
            None,
        )
        if rd_expense is None or capitalised is None:
            return None
        cap_value = node_value(capitalised) or 0.0
        cap_prior = node_extra(capitalised).get("prior_value")
        if not isinstance(cap_prior, int | float) or cap_prior <= 0:
            return None
        growth = cap_value / float(cap_prior) - 1.0
        if growth < _RD_CAP_GROWTH_THRESHOLD:
            return None
        self.judge(
            category=self.judgment_category,
            prompt=(
                f"Capitalised development costs grew {growth:.0%} while R&D expense "
                "is flat. Assess capitalisation-vs-expensing policy (IAS 38). Reply "
                "RISK=<low|medium|high>;RATIONALE=<one sentence>."
            ),
        )
        return Flag(
            target_ulid=str(capitalised.get("ulid", "")),
            category="rd_capitalisation_policy",
            materiality="medium",
            confidence=0.7,
            recommended_verification=(
                "Test capitalised development costs against IAS 38 recognition "
                "criteria; assess whether expensing is the conservative policy."
            ),
            ifrs_ref="IAS 38",
            source_refs=source_refs(
                str(capitalised.get("ulid", "")),
                str(rd_expense.get("ulid", "")),
            ),
        )

    @staticmethod
    def _confidence(
        adjustments: list[Adjustment],
        flags: list[Flag],
        rule_adjustments: list[dict[str, Any]],
    ) -> float:
        owned = [
            a for a in rule_adjustments if str(a.get("rule_id", "")).startswith(_OWNED_RULE_PREFIX)
        ]
        if not adjustments and not flags:
            return 0.8 if not owned else 0.7
        adj_conf = [a.confidence for a in adjustments] or [0.8]
        flag_conf = [f.confidence for f in flags] or [0.8]
        return round(
            min(1.0, (sum(adj_conf) / len(adj_conf) + sum(flag_conf) / len(flag_conf)) / 2), 4
        )


__all__ = ["ExpenseNormalisationSpecialist"]
