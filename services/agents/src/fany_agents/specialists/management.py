"""Management integrity specialist (AGENTS_06).

Detection focus (PRD Layer 3 table): narrative vs numbers consistency,
auditor change signals, related-party flags.

The specialist:
- **cross-checks MD&A narrative numbers against reported numbers** using the
  edges AGENTS_03's linker established (QUALIFIES/EXPLAINS/REFERS_TO between
  ManagementStatement nodes and LineItem nodes). A narrative claim that
  contradicts the reported figure is flagged (PRD Wirecard signal: "Auditor
  footnote language that deviates from standard confirmatory phrasing" +
  "Revenue recognition inconsistencies between reported growth and cash
  flow").
- **aggregates** the rule outputs (AGENTS_04) in its domain (auditor change,
  related-party flags surfaced on audit-fee line items), enriching each with
  the verbatim MD&A/footnote quote;
- **adds specialist-only judgment**: an auditor-confirmation-language flag when
  the auditor's opinion text deviates from standard confirmatory phrasing, and
  a narrative-vs-numbers inconsistency flag when a ManagementStatement cites a
  growth figure that does not match the reported number.

Uses ``fany_llm`` with the PRD routing strategy: ``judgment`` for the
narrative-vs-numbers reasoning; ``critical_flag`` only when the narrative
contradiction is severe (potential misstatement).
"""

from __future__ import annotations

import re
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

#: Rule flag categories that fall in this specialist's domain.
_OWNED_FLAG_CATEGORIES = {
    "auditor_change",
    "related_party_concentration",
}

#: Canonical IFRS names whose values narrative claims often cite.
_NUMERIC_NARRATIVE_CANONICALS = {
    "Revenue",
    "RevenueFromContracts",
    "ProfitBeforeTax",
    "ProfitForThePeriod",
}

#: Standard auditor confirmatory phrasing (deviation is a red flag).
_STANDARD_AUDITOR_PHRASES = (
    "true and fair",
    "present fairly",
    "give a true and fair view",
    "in accordance with",
)

#: A growth claim like "grew 20%" / "increased by 15%".
_GROWTH_CLAIM_RE = re.compile(
    r"(?:grew|increase[ds]?|growth|rose|up)\s+(?:[a-z]+\s+){0,3}(?:by\s+)?(\d{1,3}(?:\.\d+)?)\s*%",
    re.I,
)

#: Threshold above which a narrative-vs-numbers mismatch is critical.
_CRITICAL_MISMATCH_PP = 10.0


class ManagementIntegritySpecialist(BaseSpecialist):
    """Management integrity: narrative vs numbers, auditor change, related party."""

    name = "management"
    ifrs_domain = "ISA 560"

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

        # 1. Aggregate rule outputs in this specialist's domain (auditor change,
        #    related-party), enriching each with the verbatim quote.
        for rule_flag in rule_flags:
            category = str(rule_flag.get("category", ""))
            if category not in _OWNED_FLAG_CATEGORIES:
                continue
            target_ulid = str(rule_flag.get("target_ulid", ""))
            evidence_quote = self._evidence_quote(graph_slice, target_ulid)
            flags.append(
                Flag(
                    target_ulid=target_ulid,
                    category=category,
                    materiality=str(rule_flag.get("materiality", "high")),
                    confidence=float(rule_flag.get("confidence", 0.85)),
                    recommended_verification=self._verification(category, evidence_quote),
                    ifrs_ref=str(rule_flag.get("ifrs_ref") or self.ifrs_domain),
                    rule_id=rule_flag.get("rule_id"),
                    rule_version=rule_flag.get("rule_version"),
                    source_refs=source_refs(
                        target_ulid,
                        *self._linked_quotes(graph_slice, target_ulid),
                    ),
                )
            )

        # 2. Specialist-only: narrative vs numbers inconsistency (MD&A claim
        #    vs reported figure, using the AGENTS_03 linker edges).
        narrative_flags = self._narrative_vs_numbers_flags(graph_slice)
        flags.extend(narrative_flags)

        # 3. Specialist-only: auditor confirmation language deviation.
        auditor_flag = self._auditor_language_flag(graph_slice)
        if auditor_flag is not None:
            flags.append(auditor_flag)

        confidence = self._confidence(flags, rule_flags)
        return adjustments, flags, confidence

    # ----------------------------------------------------------- narrative
    def _narrative_vs_numbers_flags(self, graph_slice: dict[str, Any]) -> list[Flag]:
        """Flag MD&A growth claims that do not match reported figures.

        Uses the AGENTS_03 linker edges: a ManagementStatement linked
        (QUALIFIES/EXPLAINS/REFERS_TO) to a LineItem whose canonical name is a
        narrative-claim-bearing line (Revenue, ProfitBeforeTax, ...). The
        narrative growth claim is parsed and compared to the reported growth
        derived from ``extra.prior_value``.
        """
        out: list[Flag] = []
        for statement in self._management_statements(graph_slice):
            text = self._node_text(statement)
            claim = self._parse_growth_claim(text)
            if claim is None:
                continue
            canonical, claimed_pct = claim
            line_item = self._linked_line_item(
                graph_slice, str(statement.get("ulid", "")), canonical
            )
            if line_item is None:
                continue
            reported_growth = self._reported_growth(line_item)
            if reported_growth is None:
                continue
            mismatch = abs(claimed_pct - reported_growth * 100.0)
            if mismatch < _CRITICAL_MISMATCH_PP:
                continue
            is_critical = mismatch >= _CRITICAL_MISMATCH_PP * 2
            if is_critical:
                self.judge(
                    category=self.critical_category,
                    prompt=(
                        f"MD&A claims {canonical} grew {claimed_pct:.0f}%; reported "
                        f"growth is {reported_growth:.0%} (mismatch {mismatch:.0f}pp). "
                        "Assess misstatement risk (ISA 240/560). Reply "
                        "RISK=<low|medium|high>;ACTION=<one concrete verification step>."
                    ),
                )
            else:
                self.judge(
                    category=self.judgment_category,
                    prompt=(
                        f"MD&A claims {canonical} grew {claimed_pct:.0f}%; reported "
                        f"growth is {reported_growth:.0%}. Assess narrative consistency. "
                        "Reply RISK=<low|medium|high>;RATIONALE=<one sentence>."
                    ),
                )
            out.append(
                Flag(
                    target_ulid=str(statement.get("ulid", "")),
                    category="narrative_numbers_inconsistency",
                    materiality="critical" if is_critical else "high",
                    confidence=0.85 if is_critical else 0.8,
                    recommended_verification=(
                        f"MD&A claims {canonical} grew {claimed_pct:.0f}% but reported "
                        f"growth is {reported_growth:.0%} ({mismatch:.0f}pp gap); "
                        "request the reconciliation from management (ISA 560)."
                    ),
                    ifrs_ref="ISA 560",
                    source_refs=source_refs(
                        str(statement.get("ulid", "")),
                        str(line_item.get("ulid", "")),
                    ),
                )
            )
        return out

    @staticmethod
    def _parse_growth_claim(text: str) -> tuple[str, float] | None:
        """Extract a (canonical, claimed_growth_pct) from an MD&A sentence.

        Returns None when the sentence contains no growth claim. The canonical
        is inferred from the line-item label mentioned in the sentence.
        """
        match = _GROWTH_CLAIM_RE.search(text)
        if match is None:
            return None
        claimed_pct = float(match.group(1))
        lowered = text.lower()
        if "revenue" in lowered or "sales" in lowered:
            canonical = "Revenue"
        elif "profit" in lowered or "earnings" in lowered:
            canonical = "ProfitBeforeTax"
        else:
            return None
        return canonical, claimed_pct

    @staticmethod
    def _linked_line_item(
        graph_slice: dict[str, Any],
        statement_ulid: str,
        canonical: str,
    ) -> dict[str, Any] | None:
        """The LineItem a ManagementStatement is linked to via the linker edges."""
        canonicals = (
            _NUMERIC_NARRATIVE_CANONICALS
            if canonical == "ProfitBeforeTax"
            else {"Revenue", "RevenueFromContracts", "NetRevenue", "SalesRevenue"}
        )
        for relation in ("QUALIFIES", "EXPLAINS", "REFERS_TO"):
            for linked in related_nodes(graph_slice, statement_ulid, edge_type=relation):
                if linked.get("label") == "LineItem" and linked.get("canonical_ifrs") in canonicals:
                    return linked
        # Fall back: any line item with the canonical name in the slice.
        for node in line_items(graph_slice):
            if node.get("canonical_ifrs") in canonicals:
                return node
        return None

    @staticmethod
    def _reported_growth(line_item: dict[str, Any]) -> float | None:
        current = node_value(line_item)
        prior = node_extra(line_item).get("prior_value")
        if not isinstance(prior, int | float) or prior <= 0 or current is None:
            return None
        return current / float(prior) - 1.0

    # ----------------------------------------------------------- auditor
    def _auditor_language_flag(self, graph_slice: dict[str, Any]) -> Flag | None:
        """Flag auditor opinion text deviating from standard confirmatory phrasing."""
        for node in self._auditor_nodes(graph_slice):
            text = self._node_text(node)
            if not text:
                continue
            lowered = text.lower()
            if any(phrase in lowered for phrase in _STANDARD_AUDITOR_PHRASES):
                continue
            target_ulid = str(node.get("ulid", ""))
            self.judge(
                category=self.judgment_category,
                prompt=(
                    f"Auditor opinion text lacks standard confirmatory phrasing: "
                    f'"{quote(text, limit=120)}". Assess restatement / going-concern '
                    "risk (ISA 560). Reply RISK=<low|medium|high>;RATIONALE=<one sentence>."
                ),
            )
            return Flag(
                target_ulid=target_ulid,
                category="auditor_language_deviation",
                materiality="high",
                confidence=0.75,
                recommended_verification=(
                    "Review the auditor's opinion language vs standard "
                    "confirmatory phrasing; assess going-concern + key audit "
                    "matters (ISA 560, ISA 700)."
                ),
                ifrs_ref="ISA 560",
                source_refs=source_refs(target_ulid),
            )
        return None

    @staticmethod
    def _auditor_nodes(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
        raw_nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
        out: list[dict[str, Any]] = []
        for node in raw_nodes:
            if not isinstance(node, dict):
                continue
            if node.get("label") == "Footnote":
                text = str(node_extra(node).get("text") or "").lower()
                if "auditor" in text or "audit" in text:
                    out.append(node)
            elif (
                node.get("label") == "Disclosure"
                and "audit" in str(node_extra(node).get("text") or "").lower()
            ):
                out.append(node)
        out.sort(key=lambda n: str(n.get("ulid", "")))
        return out

    # ----------------------------------------------------------- shared helpers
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
    def _management_statements(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
        raw_nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
        out = [
            n for n in raw_nodes if isinstance(n, dict) and n.get("label") == "ManagementStatement"
        ]
        out.sort(key=lambda n: str(n.get("ulid", "")))
        return out

    @staticmethod
    def _verification(category: str, evidence_quote: str) -> str:
        quote_text = f' Disclosure: "{evidence_quote}".' if evidence_quote else ""
        if category == "auditor_change":
            return (
                "Review prior auditor's going-concern / key audit matters; "
                f"assess restatement risk (ISA 560){quote_text}"
            )
        if category == "related_party_concentration":
            return (
                "Confirm related-party transactions are arm's-length; request "
                f"counterparty breakdown (IAS 24){quote_text}"
            )
        return "Review management narrative consistency."

    @staticmethod
    def _confidence(flags: list[Flag], rule_flags: list[dict[str, Any]]) -> float:
        owned = [f for f in rule_flags if str(f.get("category", "")) in _OWNED_FLAG_CATEGORIES]
        if not flags:
            return 0.8 if not owned else 0.7
        conf = [f.confidence for f in flags]
        return round(min(1.0, sum(conf) / len(conf)), 4)


__all__ = ["ManagementIntegritySpecialist"]
