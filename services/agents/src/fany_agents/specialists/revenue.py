"""Revenue recognition specialist (AGENTS_06).

Detection focus (PRD Layer 3 table): booking policies, milestone billing,
channel stuffing, related-party revenues.

The specialist:
- **aggregates** the rule outputs (AGENTS_04) that fall in its domain
  (related-party concentration, milestone billing, channel-stuffing), turning
  each rule flag into an evidence-backed specialist flag that cites the graph
  entity ULIDs + verbatim quotes the rule fired on;
- **adds specialist-only judgment** the rules cannot express: a revenue vs
  cash-flow growth divergence (PRD Wirecard signal: "Revenue recognition
  inconsistencies between reported growth and cash flow generation"), and a
  related-party revenue concentration add-back when a related-party amount is
  disclosed but not separately removed from normalised revenue.

Uses ``fany_llm`` with the PRD routing strategy: ``judgment`` for the
growth-vs-cashflow reasoning; ``critical_flag`` only when the divergence is
severe (the highest-stakes flag).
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
_REVENUE_CANONICALS = {"Revenue", "RevenueFromContracts", "DeferredRevenue", "NetRevenue"}

#: Rule flag categories that fall in this specialist's domain.
_OWNED_FLAG_CATEGORIES = {
    "related_party_concentration",
    "channel_stuffing",
    "revenue_recognition_timing",
}

#: Related-party revenue share above which the flag is escalated to critical.
_CRITICAL_RELATED_PARTY_SHARE = 0.25

#: Revenue growth vs operating-cashflow growth divergence threshold (pp).
_GROWTH_DIVERGENCE_PP = 15.0


class RevenueRecognitionSpecialist(BaseSpecialist):
    """Revenue recognition: booking policies, milestone billing, channel stuffing."""

    name = "revenue"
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
        revenue_nodes = [
            n for n in line_items(graph_slice) if n.get("canonical_ifrs") in _REVENUE_CANONICALS
        ]
        adjustments: list[Adjustment] = []
        flags: list[Flag] = []

        # 1. Aggregate rule outputs in this specialist's domain, enriching each
        #    with a verbatim quote + IFRS ref so the red-flags report carries
        #    evidence the analyst can act on.
        for rule_flag in rule_flags:
            category = str(rule_flag.get("category", ""))
            if category not in _OWNED_FLAG_CATEGORIES:
                continue
            target_ulid = str(rule_flag.get("target_ulid", ""))
            evidence_quote = self._evidence_quote(graph_slice, target_ulid)
            related_party_share = self._related_party_share(target_ulid, graph_slice)
            is_critical = (
                category == "related_party_concentration"
                and related_party_share is not None
                and related_party_share >= _CRITICAL_RELATED_PARTY_SHARE
            )
            verification = self._verification(category, related_party_share, evidence_quote)
            flags.append(
                Flag(
                    target_ulid=target_ulid,
                    category=category,
                    materiality=str(rule_flag.get("materiality", "high")),
                    confidence=float(rule_flag.get("confidence", 0.8)),
                    recommended_verification=verification,
                    ifrs_ref=str(rule_flag.get("ifrs_ref") or self.ifrs_domain),
                    rule_id=rule_flag.get("rule_id"),
                    rule_version=rule_flag.get("rule_version"),
                    source_refs=source_refs(
                        target_ulid, *self._linked_quotes(graph_slice, target_ulid)
                    ),
                )
            )
            if is_critical:
                # PRD: critical_flag only for the highest-stakes flags.
                self.judge(
                    category=self.critical_category,
                    prompt=self._critical_prompt(revenue_nodes, related_party_share),
                )

        # 2. Specialist-only: related-party revenue add-back to normalised
        #    revenue when a related-party amount is disclosed on a revenue node.
        for node in revenue_nodes:
            related = node_extra(node).get("related_party_amount")
            value = node_value(node)
            if not isinstance(related, int | float) or value in (None, 0):
                continue
            share = float(related) / float(value) if value is not None else 0.0
            if share <= 0.05:
                continue
            adjustments.append(
                Adjustment(
                    line_item_ulid=str(node.get("ulid", "")),
                    delta_amount=-float(related),
                    rationale=(
                        f"Remove {share:.0%} related-party revenue from normalised "
                        f"revenue (arm's-length not confirmed; {self.ifrs_domain})."
                    ),
                    confidence=0.85 if share >= 0.1 else 0.7,
                    ifrs_ref="IAS 24",
                    source_refs=source_refs(str(node.get("ulid", ""))),
                    impact_estimate=float(related),
                )
            )

        # 3. Specialist-only: revenue growth vs operating cash-flow divergence.
        divergence_flag = self._growth_vs_cashflow_flag(graph_slice)
        if divergence_flag is not None:
            flags.append(divergence_flag)

        confidence = self._confidence(flags, adjustments, rule_flags)
        return adjustments, flags, confidence

    # ----------------------------------------------------------- helpers
    def _evidence_quote(self, graph_slice: dict[str, Any], target_ulid: str) -> str:
        """A verbatim quote qualifying the revenue figure (QUALIFIES/EXPLAINS edge)."""
        for relation in ("QUALIFIES", "EXPLAINS", "REFERS_TO"):
            for linked in related_nodes(graph_slice, target_ulid, edge_type=relation):
                text = self._node_text(linked)
                if text:
                    return quote(text)
        # Fall back to the line item's own reported label.
        for node in line_items(graph_slice):
            if str(node.get("ulid", "")) == target_ulid:
                return quote(str(node.get("reported_label") or node.get("name") or ""))
        return ""

    @staticmethod
    def _linked_quotes(graph_slice: dict[str, Any], target_ulid: str) -> list[str]:
        """ULIDs of footnotes/MD&A/news linked to the revenue line item."""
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
    def _related_party_share(target_ulid: str, graph_slice: dict[str, Any]) -> float | None:
        for node in line_items(graph_slice):
            if str(node.get("ulid", "")) != target_ulid:
                continue
            related = (node.get("extra") or {}).get("related_party_amount")
            value = node.get("value")
            if isinstance(related, int | float) and isinstance(value, int | float) and value:
                return float(related) / float(value)
        return None

    @staticmethod
    def _verification(
        category: str, related_party_share: float | None, evidence_quote: str = ""
    ) -> str:
        quote_text = f' Evidence: "{evidence_quote}".' if evidence_quote else ""
        if category == "related_party_concentration":
            share = f" ({related_party_share:.0%} of revenue)" if related_party_share else ""
            return (
                f"Confirm related-party revenue is arm's-length and recoverable; "
                f"request counterparty breakdown + collectibility evidence "
                f"(IAS 24, IFRS 15){share}.{quote_text}"
            )
        if category == "channel_stuffing":
            return (
                "Compare sell-through vs shipments; test for revenue recognised "
                f"ahead of control transfer (IFRS 15).{quote_text}"
            )
        if category == "revenue_recognition_timing":
            return (
                "Verify the milestone reflects transfer of control; reconcile % complete "
                f"vs cash billing (IFRS 15).{quote_text}"
            )
        return f"Review revenue recognition policy against IFRS 15.{quote_text}"

    def _critical_prompt(
        self,
        revenue_nodes: list[dict[str, Any]],
        related_party_share: float | None,
    ) -> str:
        share = f"{related_party_share:.0%}" if related_party_share is not None else "unknown"
        targets = ", ".join(str(n.get("ulid", "")) for n in revenue_nodes[:3])
        return (
            "You are a forensic revenue analyst. Assess whether the related-party "
            f"revenue concentration ({share}) on revenue nodes [{targets}] indicates "
            "revenue recognition fraud risk. Reply with one line: "
            "RISK=<low|medium|high>;ACTION=<one concrete verification step>."
        )

    def _growth_vs_cashflow_flag(self, graph_slice: dict[str, Any]) -> Flag | None:
        """Flag a revenue-growth vs operating-cashflow-growth divergence.

        PRD Wirecard signal: "Revenue recognition inconsistencies between
        reported growth and cash flow generation." Uses ``judgment`` to reason
        about the divergence once the deterministic threshold is breached.

        Revenue and operating-cash-flow growth are computed symmetrically over
        every matching line item that carries an ``extra.prior_value`` (the
        enrichment attaches prior-period values per annual report), so a
        multi-year slice aggregates the divergence across periods rather than
        silently dropping it by picking one cash-flow node by ULID order.
        """
        revenue_nodes = [
            n for n in line_items(graph_slice) if n.get("canonical_ifrs") in _REVENUE_CANONICALS
        ]
        cf_nodes = [
            n
            for n in line_items(graph_slice)
            if n.get("canonical_ifrs") == "CashFlowFromOperatingActivities"
        ]
        rev_growth = self._growth_rate(revenue_nodes)
        cf_growth = self._growth_rate(cf_nodes)
        if rev_growth is None or cf_growth is None:
            return None
        divergence = rev_growth - cf_growth
        if divergence < _GROWTH_DIVERGENCE_PP / 100.0:
            return None
        target_ulid = str(revenue_nodes[0].get("ulid", "")) if revenue_nodes else ""
        cf_ref_ulid = str(cf_nodes[0].get("ulid", "")) if cf_nodes else ""
        # PRD routing: judgment for anomaly reasoning on the divergence.
        self.judge(
            category=self.judgment_category,
            prompt=(
                "Revenue grew "
                f"{rev_growth:.0%} while operating cash flow grew {cf_growth:.0%}. "
                f"Assess revenue recognition risk (IFRS 15). Reply "
                f"RISK=<low|medium|high>;RATIONALE=<one sentence>."
            ),
        )
        return Flag(
            target_ulid=target_ulid,
            category="revenue_cashflow_divergence",
            materiality="high",
            confidence=0.8,
            recommended_verification=(
                f"Reconcile the {divergence:.0%} revenue-vs-cashflow growth gap; "
                "test for revenue pull-forward or uncollected receivables (IFRS 15)."
            ),
            ifrs_ref=self.ifrs_domain,
            source_refs=source_refs(target_ulid, cf_ref_ulid),
        )

    @staticmethod
    def _growth_rate(nodes: list[dict[str, Any]]) -> float | None:
        """Revenue/cashflow growth derived from ``extra.prior_value`` if present."""
        if not nodes:
            return None
        current = sum(v for n in nodes if (v := node_value(n)) is not None) or None
        priors: list[float] = []
        for node in nodes:
            extra = node_extra(node)
            prior = extra.get("prior_value")
            if isinstance(prior, int | float):
                priors.append(float(prior))
        if current is None or not priors:
            return None
        prior_total = sum(priors)
        if prior_total <= 0:
            return None
        return current / prior_total - 1.0

    @staticmethod
    def _confidence(
        flags: list[Flag],
        adjustments: list[Adjustment],
        rule_flags: list[dict[str, Any]],
    ) -> float:
        owned = [f for f in rule_flags if str(f.get("category", "")) in _OWNED_FLAG_CATEGORIES]
        if not flags and not adjustments:
            return 0.8 if not owned else 0.7
        flag_conf = [f.confidence for f in flags] or [0.8]
        adj_conf = [a.confidence for a in adjustments] or [0.8]
        return round(
            min(1.0, (sum(flag_conf) / len(flag_conf) + sum(adj_conf) / len(adj_conf)) / 2), 4
        )


__all__ = ["RevenueRecognitionSpecialist"]
