"""Balance sheet quality specialist (AGENTS_06).

Detection focus (PRD Layer 3 table): goodwill impairment signals, asset
valuation, off-balance-sheet exposures.

The specialist:
- **aggregates** the rule outputs (AGENTS_04) in its domain (goodwill
  impairment risk, off-balance-sheet exposure), enriching each with the
  computed ratio + verbatim quote;
- **adds specialist-only judgment** the rules cannot express: a goodwill-to-
  equity impairment signal when goodwill exceeds a material share of equity
  (IAS 36), and an off-balance-sheet exposure flag derived from related-party
  / contingent-liability disclosures (PRD Wirecard signal: "Third-party
  acquirer balance sheet exposure not adequately disclosed").

Uses ``fany_llm`` with the PRD routing strategy: ``judgment`` for goodwill
impairment reasoning; ``critical_flag`` only when the goodwill-to-equity ratio
is severe (the highest-stakes flag — a likely impairment).
"""

from __future__ import annotations

from typing import Any

from fany_agents.protocol import Adjustment, Flag
from fany_agents.specialists.base import (
    BaseSpecialist,
    line_items,
    node_value,
    quote,
    related_nodes,
    source_refs,
)

#: Canonical IFRS names this specialist owns.
_GOODWILL_CANONICALS = {"Goodwill"}
_INTANGIBLE_CANONICALS = {
    "IntangibleAssets",
    "OtherIntangibleAssets",
    "CapitalisedDevelopmentCosts",
    "Software",
}
_PPE_CANONICALS = {
    "PropertyPlantAndEquipment",
    "LandAndBuildings",
    "PlantAndEquipment",
    "InvestmentProperty",
}
_EQUITY_CANONICALS = {"EquityAttributableToShareholders", "TotalEquity"}
_ASSET_CANONICALS = _GOODWILL_CANONICALS | _INTANGIBLE_CANONICALS | _PPE_CANONICALS

#: Rule flag categories that fall in this specialist's domain.
_OWNED_FLAG_CATEGORIES = {
    "goodwill_impairment_risk",
    "off_balance_sheet",
}

#: Goodwill-to-equity ratio thresholds (IAS 36 impairment indicator).
_GOODWILL_EQUITY_HIGH = 0.30
_GOODWILL_EQUITY_CRITICAL = 0.50


class BalanceSheetQualitySpecialist(BaseSpecialist):
    """Balance sheet quality: goodwill, asset valuation, off-balance-sheet."""

    name = "balance_sheet"
    ifrs_domain = "IAS 36"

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
        goodwill = self._sum(nodes, _GOODWILL_CANONICALS)
        equity = self._sum(nodes, _EQUITY_CANONICALS)

        adjustments: list[Adjustment] = []
        flags: list[Flag] = []

        # 1. Aggregate rule outputs in this specialist's domain, attaching the
        #    computed ratio so the analyst sees the balance-sheet exposure.
        for rule_flag in rule_flags:
            category = str(rule_flag.get("category", ""))
            if category not in _OWNED_FLAG_CATEGORIES:
                continue
            target_ulid = str(rule_flag.get("target_ulid", ""))
            ratio = self._ratio_for(category, goodwill, equity)
            evidence_quote = self._evidence_quote(graph_slice, target_ulid)
            flags.append(
                Flag(
                    target_ulid=target_ulid,
                    category=category,
                    materiality=str(rule_flag.get("materiality", "high")),
                    confidence=float(rule_flag.get("confidence", 0.8)),
                    recommended_verification=self._verification(category, ratio, evidence_quote),
                    ifrs_ref=str(rule_flag.get("ifrs_ref") or self.ifrs_domain),
                    rule_id=rule_flag.get("rule_id"),
                    rule_version=rule_flag.get("rule_version"),
                    source_refs=source_refs(
                        target_ulid,
                        *self._linked_quotes(graph_slice, target_ulid),
                    ),
                )
            )

        # 2. Specialist-only: goodwill-to-equity impairment signal (IAS 36).
        goodwill_flag = self._goodwill_impairment_flag(graph_slice, goodwill, equity)
        if goodwill_flag is not None:
            flags.append(goodwill_flag)

        # 3. Specialist-only: off-balance-sheet exposure from disclosures.
        off_balance_flag = self._off_balance_disclosure_flag(graph_slice)
        if off_balance_flag is not None:
            flags.append(off_balance_flag)

        confidence = self._confidence(flags, goodwill, equity, rule_flags)
        return adjustments, flags, confidence

    # ----------------------------------------------------------- helpers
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
    def _ratio_for(category: str, goodwill: float, equity: float) -> float | None:
        if category == "goodwill_impairment_risk" and equity > 0:
            return goodwill / equity
        return None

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
    def _verification(category: str, ratio: float | None, evidence_quote: str) -> str:
        ratio_text = f" (goodwill/equity: {ratio:.0%})" if ratio is not None else ""
        quote_text = f' Disclosure: "{evidence_quote}".' if evidence_quote else ""
        if category == "goodwill_impairment_risk":
            return (
                "Perform goodwill impairment test; review CGU cash-flow "
                f"assumptions + recoverable amount (IAS 36){ratio_text}.{quote_text}"
            )
        if category == "off_balance_sheet":
            return (
                "Reconcile IFRS 16 ROU assets vs pre-IFRS 16 operating leases; "
                f"assess EBITDA uplift consistency (IFRS 16){ratio_text}.{quote_text}"
            )
        return "Review balance sheet quality + asset valuation."

    def _goodwill_impairment_flag(
        self,
        graph_slice: dict[str, Any],
        goodwill: float,
        equity: float,
    ) -> Flag | None:
        """Flag a goodwill impairment signal when goodwill is material vs equity.

        PRD: "goodwill impairment signals". IAS 36 indicator: goodwill exceeds a
        material share of equity (the recoverable amount test must be run).
        """
        if goodwill <= 0 or equity <= 0:
            return None
        ratio = goodwill / equity
        if ratio < _GOODWILL_EQUITY_HIGH:
            return None
        nodes = line_items(graph_slice)
        target_ulid = self._first_ulid(nodes, _GOODWILL_CANONICALS)
        is_critical = ratio >= _GOODWILL_EQUITY_CRITICAL
        if is_critical:
            # PRD: critical_flag only for the highest-stakes flags.
            self.judge(
                category=self.critical_category,
                prompt=(
                    f"Goodwill/equity = {ratio:.0%} (>= {_GOODWILL_EQUITY_CRITICAL:.0%}). "
                    "Assess impairment risk against CGU recoverable amount (IAS 36). "
                    "Reply RISK=<low|medium|high>;ACTION=<one concrete verification step>."
                ),
            )
        else:
            self.judge(
                category=self.judgment_category,
                prompt=(
                    f"Goodwill/equity = {ratio:.0%}. Assess IAS 36 impairment indicator. "
                    "Reply RISK=<low|medium|high>;RATIONALE=<one sentence>."
                ),
            )
        return Flag(
            target_ulid=target_ulid,
            category="goodwill_impairment_risk",
            materiality="critical" if is_critical else "high",
            confidence=0.85 if is_critical else 0.8,
            recommended_verification=(
                f"Goodwill is {ratio:.0%} of equity; perform IAS 36 impairment "
                "test on the CGU and review recoverable-amount assumptions."
            ),
            ifrs_ref="IAS 36",
            source_refs=source_refs(target_ulid),
        )

    def _off_balance_disclosure_flag(self, graph_slice: dict[str, Any]) -> Flag | None:
        """Flag off-balance-sheet exposure surfaced in disclosures/MD&A.

        PRD Wirecard signal: "Third-party acquirer balance sheet exposure not
        adequately disclosed." Detects disclosure text mentioning contingent
        liabilities / related-party / acquirer exposure that the line-item
        rules cannot reach.
        """
        keywords = (
            "contingent",
            "off-balance",
            "off balance",
            "third-party",
            "third party",
            "acquirer",
            "guarantee",
            "undisclosed",
        )
        for node in self._disclosure_nodes(graph_slice):
            text = self._node_text(node).lower()
            if not any(kw in text for kw in keywords):
                continue
            target_ulid = str(node.get("ulid", ""))
            return Flag(
                target_ulid=target_ulid,
                category="off_balance_sheet",
                materiality="high",
                confidence=0.75,
                recommended_verification=(
                    "Reconcile the disclosed contingent/third-party exposure to "
                    "the balance sheet; assess whether the exposure is "
                    "adequately recognised (IFRS 7, IAS 37)."
                ),
                ifrs_ref="IFRS 7",
                source_refs=source_refs(target_ulid),
            )
        return None

    @staticmethod
    def _disclosure_nodes(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
        raw_nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
        out: list[dict[str, Any]] = []
        for node in raw_nodes:
            if not isinstance(node, dict):
                continue
            if node.get("label") in {"Footnote", "Disclosure", "ExternalSignal"}:
                out.append(node)
        out.sort(key=lambda n: str(n.get("ulid", "")))
        return out

    @staticmethod
    def _first_ulid(nodes: list[dict[str, Any]], canonicals: set[str]) -> str:
        for node in nodes:
            if node.get("canonical_ifrs") in canonicals:
                return str(node.get("ulid", ""))
        return ""

    @staticmethod
    def _confidence(
        flags: list[Flag],
        goodwill: float,
        equity: float,
        rule_flags: list[dict[str, Any]],
    ) -> float:
        owned = [f for f in rule_flags if str(f.get("category", "")) in _OWNED_FLAG_CATEGORIES]
        if not flags:
            # Higher confidence when goodwill/equity could be computed.
            return 0.8 if (goodwill > 0 and equity > 0 or not owned) else 0.7
        conf = [f.confidence for f in flags]
        return round(min(1.0, sum(conf) / len(conf)), 4)


__all__ = ["BalanceSheetQualitySpecialist"]
