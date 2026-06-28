"""Working capital specialist (AGENTS_06).

Detection focus (PRD Layer 3 table): DSO/DIO/DPO trends, factoring detection,
covenant manipulation.

The specialist:
- **computes** DSO / DIO / DPO from the graph slice directly (AGENTS_06
  implementation note: "Working-capital agent computes DSO/DIO/DPO from the
  graph; flag trend reversals + factoring from disclosures");
- **aggregates** the rule outputs (AGENTS_04) in its domain (DSO deterioration,
  factoring, inventory build, DPO stretch), enriching each with the computed
  metric value + verbatim quote;
- **adds specialist-only judgment**: a sharp DSO deterioration flag (PRD
  Wirecard signal: revenue growth unbacked by cash) and a factoring-without-
  recourse covenant flag when a factored-receivables disclosure is present.

Uses ``fany_llm`` with the PRD routing strategy: ``judgment`` for the DSO
trend reasoning; ``critical_flag`` is reserved for the highest-stakes flags and
is not used in this specialist (working-capital flags are high but not
critical-severity by default).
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

#: Canonical IFRS names this specialist owns.
_RECEIVABLES_CANONICALS = {"TradeReceivables", "AccountsReceivable", "OtherReceivables"}
_INVENTORY_CANONICALS = {"Inventories", "RawMaterials", "FinishedGoods"}
_PAYABLES_CANONICALS = {"TradePayables", "OtherPayables"}
_REVENUE_CANONICALS = {"Revenue", "RevenueFromContracts", "NetRevenue", "SalesRevenue"}
_COGS_CANONICALS = {"CostOfSales", "CostOfMaterials", "CostOfServices"}

#: Rule flag categories that fall in this specialist's domain.
_OWNED_FLAG_CATEGORIES = {
    "dso_deterioration",
    "factoring",
    "channel_stuffing",  # inventory build-up overlaps working capital
    "dpo_stretch",
    "inventory_build",
}

#: DSO deterioration thresholds (days).
_DSO_DETERIORATION_DAYS = 15.0
_DSO_DETERIORATION_RATIO = 0.25  # 25% increase vs prior


class WorkingCapitalSpecialist(BaseSpecialist):
    """Working capital: DSO/DIO/DPO trends, factoring, covenant manipulation."""

    name = "working_capital"
    ifrs_domain = "IFRS 15"

    def analyse(
        self,
        *,
        deal_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]],
        rule_flags: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> tuple[list[Adjustment], list[Flag], float]:
        nodes = line_items(graph_slice)
        revenue = self._sum(nodes, _REVENUE_CANONICALS)
        cogs = self._sum(nodes, _COGS_CANONICALS)
        receivables = self._sum(nodes, _RECEIVABLES_CANONICALS)
        inventory = self._sum(nodes, _INVENTORY_CANONICALS)
        payables = self._sum(nodes, _PAYABLES_CANONICALS)

        dso = self._days(receivables, revenue)
        dio = self._days(inventory, cogs)
        dpo = self._days(payables, cogs)

        adjustments: list[Adjustment] = []
        flags: list[Flag] = []

        # 1. Aggregate rule outputs in this specialist's domain, attaching the
        #    computed metric so the analyst sees the working-capital number the
        #    rule fired on.
        for rule_flag in rule_flags:
            category = str(rule_flag.get("category", ""))
            if category not in _OWNED_FLAG_CATEGORIES:
                continue
            target_ulid = str(rule_flag.get("target_ulid", ""))
            metric = self._metric_for_category(category, dso, dio, dpo)
            evidence_quote = self._evidence_quote(graph_slice, target_ulid)
            flags.append(
                Flag(
                    target_ulid=target_ulid,
                    category=category,
                    materiality=str(rule_flag.get("materiality", "high")),
                    confidence=float(rule_flag.get("confidence", 0.75)),
                    recommended_verification=self._verification(category, metric, evidence_quote),
                    ifrs_ref=str(rule_flag.get("ifrs_ref") or self.ifrs_domain),
                    rule_id=rule_flag.get("rule_id"),
                    rule_version=rule_flag.get("rule_version"),
                    source_refs=source_refs(
                        target_ulid,
                        *self._linked_quotes(graph_slice, target_ulid),
                    ),
                )
            )

        # 2. Specialist-only: sharp DSO deterioration (trend reversal).
        dso_flag = self._dso_deterioration_flag(graph_slice, dso)
        if dso_flag is not None:
            flags.append(dso_flag)

        # 3. Specialist-only: factoring-without-recourse covenant flag.
        factoring_flag = self._factoring_covenant_flag(graph_slice)
        if factoring_flag is not None:
            flags.append(factoring_flag)

        confidence = self._confidence(flags, dso, dio, dpo, rule_flags)
        return adjustments, flags, confidence

    # ----------------------------------------------------------- metrics
    @staticmethod
    def _sum(nodes: list[dict[str, Any]], canonicals: set[str]) -> float:
        total = 0.0
        found = False
        for node in nodes:
            if node.get("canonical_ifrs") in canonicals:
                value = node_value(node)
                if value is not None:
                    total += value
                    found = True
        return total if found else 0.0

    @staticmethod
    def _days(numerator: float, denominator: float) -> float | None:
        if denominator <= 0 or numerator <= 0:
            return None
        return round(numerator / denominator * 365.0, 1)

    @staticmethod
    def _metric_for_category(
        category: str, dso: float | None, dio: float | None, dpo: float | None
    ) -> float | None:
        if category in ("dso_deterioration", "factoring"):
            return dso
        if category in ("inventory_build", "channel_stuffing"):
            return dio
        if category == "dpo_stretch":
            return dpo
        return None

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

    @staticmethod
    def _verification(category: str, metric: float | None, evidence_quote: str) -> str:
        metric_text = f" (current: {metric:.0f} days)" if metric is not None else ""
        quote_text = f' Disclosure: "{evidence_quote}".' if evidence_quote else ""
        if category == "dso_deterioration":
            return (
                "Compute 3-year DSO trend; check for revenue pull-forward or "
                f"uncollected receivables (IFRS 15){metric_text}.{quote_text}"
            )
        if category == "factoring":
            return (
                "Determine if factoring is with or without recourse; assess "
                f"covenant impact (IFRS 9){metric_text}.{quote_text}"
            )
        if category == "dpo_stretch":
            return (
                "Check supplier-payment stretch vs prior periods; assess "
                f"liquidity quality{metric_text}.{quote_text}"
            )
        if category in ("inventory_build", "channel_stuffing"):
            return (
                "Compare sell-through vs shipments; test for revenue recognised "
                f"ahead of control transfer (IFRS 15){metric_text}.{quote_text}"
            )
        return "Review working-capital trend vs revenue growth."

    def _dso_deterioration_flag(
        self, graph_slice: dict[str, Any], dso: float | None
    ) -> Flag | None:
        """Flag a sharp DSO deterioration (trend reversal).

        PRD: "flag trend reversals". Computed from the graph: current DSO vs
        prior DSO derived from ``extra.prior_value`` on receivables + revenue.
        """
        nodes = line_items(graph_slice)
        revenue = self._sum(nodes, _REVENUE_CANONICALS)
        receivables = self._sum(nodes, _RECEIVABLES_CANONICALS)
        prior_revenue = self._prior_sum(nodes, _REVENUE_CANONICALS)
        prior_receivables = self._prior_sum(nodes, _RECEIVABLES_CANONICALS)
        if revenue <= 0 or receivables <= 0:
            return None
        prior_dso = self._days(prior_receivables, prior_revenue) if prior_revenue > 0 else None
        if prior_dso is None:
            return None
        if dso is None:
            return None
        delta_days = dso - prior_dso
        delta_ratio = (dso - prior_dso) / prior_dso if prior_dso > 0 else 0.0
        if delta_days < _DSO_DETERIORATION_DAYS and delta_ratio < _DSO_DETERIORATION_RATIO:
            return None
        target_ulid = self._first_ulid(nodes, _RECEIVABLES_CANONICALS)
        self.judge(
            category=self.judgment_category,
            prompt=(
                f"DSO rose from {prior_dso:.0f} to {dso:.0f} days "
                f"(+{delta_days:.0f}d, +{delta_ratio:.0%}). Assess whether this "
                "reflects revenue pull-forward or uncollected receivables (IFRS 15). "
                "Reply RISK=<low|medium|high>;RATIONALE=<one sentence>."
            ),
        )
        return Flag(
            target_ulid=target_ulid,
            category="dso_deterioration",
            materiality="high",
            confidence=0.8,
            recommended_verification=(
                f"DSO rose {delta_days:.0f} days ({delta_ratio:.0%}); reconcile the "
                "deterioration to revenue recognition timing + collectibility (IFRS 15)."
            ),
            ifrs_ref=self.ifrs_domain,
            source_refs=source_refs(target_ulid),
        )

    def _factoring_covenant_flag(self, graph_slice: dict[str, Any]) -> Flag | None:
        """Flag factoring disclosures (with/without recourse) for covenant impact."""
        nodes = line_items(graph_slice)
        receivable_nodes = [n for n in nodes if n.get("canonical_ifrs") in _RECEIVABLES_CANONICALS]
        factored = [n for n in receivable_nodes if node_extra(n).get("factored")]
        if not factored:
            return None
        target_ulid = str(factored[0].get("ulid", ""))
        recourse = node_extra(factored[0]).get("factoring_recourse")
        with_recourse = "without recourse" if recourse == "without" else "with recourse"
        return Flag(
            target_ulid=target_ulid,
            category="factoring",
            materiality="medium",
            confidence=0.8,
            recommended_verification=(
                f"Receivables are factored {with_recourse}; assess covenant "
                "impact + whether the transfer qualifies for derecognition (IFRS 9)."
            ),
            ifrs_ref="IFRS 9",
            source_refs=source_refs(target_ulid),
        )

    @staticmethod
    def _prior_sum(nodes: list[dict[str, Any]], canonicals: set[str]) -> float:
        total = 0.0
        found = False
        for node in nodes:
            if node.get("canonical_ifrs") in canonicals:
                prior = node_extra(node).get("prior_value")
                if isinstance(prior, int | float):
                    total += float(prior)
                    found = True
        return total if found else 0.0

    @staticmethod
    def _first_ulid(nodes: list[dict[str, Any]], canonicals: set[str]) -> str:
        for node in nodes:
            if node.get("canonical_ifrs") in canonicals:
                return str(node.get("ulid", ""))
        return ""

    @staticmethod
    def _confidence(
        flags: list[Flag],
        dso: float | None,
        dio: float | None,
        dpo: float | None,
        rule_flags: list[dict[str, Any]],
    ) -> float:
        owned = [f for f in rule_flags if str(f.get("category", "")) in _OWNED_FLAG_CATEGORIES]
        if not flags:
            # Higher confidence when the metrics could actually be computed.
            computed = sum(1 for m in (dso, dio, dpo) if m is not None)
            return min(0.85, 0.7 + 0.05 * computed) if owned else 0.8
        conf = [f.confidence for f in flags]
        return round(min(1.0, sum(conf) / len(conf)), 4)


__all__ = ["WorkingCapitalSpecialist"]
