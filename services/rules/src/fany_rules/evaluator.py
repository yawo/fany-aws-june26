"""Rule execution engine (AGENTS_04).

Loads the active release, evaluates every rule against a deal's graph slice,
and emits ``Adjustment[]`` + ``Flag[]``. The engine is:

- **deterministic**: rules fire in ``(rule_id, rule_version)`` order; graph
  nodes are iterated in ULID order; no wall-clock reads inside a rule.
- **audit-logged**: every evaluation records ``rule_id``, ``rule_version``,
  ``confidence``, ``input_refs``, ``output_refs`` via the operator-level
  ``Context.touched`` list (the audit row is automatic, not author-burdened).
- **non-mutating**: it only *proposes* adjustments/flags for AGENTS_06 to
  aggregate; financials are never mutated directly.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from fany_config import new_id

from fany_rules.confidence import compute_confidence
from fany_rules.operators import TEXT_LABELS, Context, evaluate
from fany_rules.rule import (
    Adjustment,
    Flag,
    Rule,
    RuleActionType,
)
from fany_rules.store import RuleStore

log = logging.getLogger("fany_rules.evaluator")


def _node_text(node: dict[str, Any]) -> str:
    extra = node.get("extra")
    text = extra.get("text") if isinstance(extra, dict) else None
    return str(text or node.get("name") or "")


@dataclass
class AuditEvent:
    """One rule-firing audit row (consumed by AGENTS_08)."""

    ulid: str = field(default_factory=new_id)
    rule_id: str = ""
    rule_version: str = ""
    deal_id: str = ""
    confidence: float = 0.0
    input_refs: list[str] = field(default_factory=list)
    output_refs: list[str] = field(default_factory=list)
    action_type: str = ""
    actor: str = "fany-rules"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ulid": self.ulid,
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "deal_id": self.deal_id,
            "confidence": round(self.confidence, 4),
            "input_refs": list(self.input_refs),
            "output_refs": list(self.output_refs),
            "action_type": self.action_type,
            "actor": self.actor,
        }


@dataclass
class RunResult:
    """Output of one ``POST /rules/run`` invocation."""

    deal_id: str
    release_version: str
    adjustments: list[Adjustment] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    audit_events: list[AuditEvent] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "deal_id": self.deal_id,
            "release_version": self.release_version,
            "adjustments": [a.model_dump(mode="json") for a in self.adjustments],
            "flags": [f.model_dump(mode="json") for f in self.flags],
            "audit_events": [e.to_dict() for e in self.audit_events],
        }


class Engine:
    """Evaluates the active release against a deal's graph slice.

    The graph slice is the dict shape returned by AGENTS_02's
    ``GET /graph/query`` (``{"nodes": [...], "edges": [...]}``). The engine
    only reads it; it never writes back to the graph.
    """

    def __init__(self, store: RuleStore) -> None:
        self._store = store

    def run(self, deal_id: str, graph_slice: dict[str, Any]) -> RunResult:
        """Evaluate the active release against ``graph_slice``.

        Determinism contract: the same ``(release, graph_slice)`` produces
        byte-identical ``Adjustment[]`` + ``Flag[]`` (test_determinism.py).
        """
        release = self._store.current_release()
        if release is None:
            return RunResult(deal_id=deal_id, release_version="")
        rules = self._load_active_rules(release.rule_keys)
        nodes = self._candidate_nodes(graph_slice)
        result = RunResult(deal_id=deal_id, release_version=release.version)
        # Deterministic firing order: (rule_id, rule_version) then node ULID.
        # A note is often extracted twice (Footnote + Disclosure); a text rule
        # fires once per distinct text, not once per copy.
        for rule in rules:
            seen_text: set[str] = set()
            adjusts = rule.action.type is RuleActionType.ADJUSTMENT
            for node in nodes:
                # An add-back adjusts a statement line; a notes table only
                # breaks one down (an asset schedule's impairment column is
                # not an expense line).
                if adjusts and node.get("statement_kind") == "notes":
                    continue
                if node.get("label") in TEXT_LABELS:
                    text = " ".join(str(_node_text(node)).lower().split())
                    if text in seen_text:
                        continue
                    if self._evaluate_rule(rule, node, graph_slice, deal_id, result):
                        seen_text.add(text)
                    continue
                self._evaluate_rule(rule, node, graph_slice, deal_id, result)
        return result

    def _load_active_rules(self, rule_keys: list[tuple[str, str]]) -> list[Rule]:
        rules: list[Rule] = []
        for rule_id, version in rule_keys:
            rule = self._store.get_rule(rule_id, version)
            if rule is not None:
                rules.append(rule)
        rules.sort(key=lambda r: (r.id, r.version))
        return rules

    @staticmethod
    def _candidate_nodes(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
        """Line items plus the text nodes ``disclosure.text_contains`` rules read."""
        nodes = graph_slice.get("nodes", [])
        if not isinstance(nodes, list):
            return []
        wanted = {"LineItem"} | TEXT_LABELS
        candidates = [n for n in nodes if isinstance(n, dict) and n.get("label") in wanted]
        candidates.sort(key=lambda n: str(n.get("ulid", "")))
        return candidates

    def _evaluate_rule(
        self,
        rule: Rule,
        node: dict[str, Any],
        graph_slice: dict[str, Any],
        deal_id: str,
        result: RunResult,
    ) -> bool:
        """Evaluate one rule on one node; True when it fired."""
        ctx = Context(node=node, graph_slice=graph_slice, deal_id=deal_id)
        try:
            fired = evaluate(rule.condition, ctx)
        except Exception as exc:
            log.warning(
                "rule %s v%s failed on node %s: %s", rule.id, rule.version, node.get("ulid"), exc
            )
            return False
        if not fired:
            return False
        confidence = compute_confidence(rule.action.confidence_weight, node)
        input_refs = list(ctx.touched)
        if node.get("ulid") and node["ulid"] not in input_refs:
            input_refs.insert(0, node["ulid"])
        if rule.action.type is RuleActionType.ADJUSTMENT:
            adj = self._build_adjustment(rule, node, ctx, deal_id, confidence, input_refs)
            if adj is not None:
                result.adjustments.append(adj)
                result.audit_events.append(
                    AuditEvent(
                        rule_id=rule.id,
                        rule_version=rule.version,
                        deal_id=deal_id,
                        confidence=confidence,
                        input_refs=input_refs,
                        output_refs=[adj.ulid],
                        action_type="adjustment",
                    )
                )
        else:  # FLAG
            flag = self._build_flag(rule, node, deal_id, confidence, input_refs)
            result.flags.append(flag)
            result.audit_events.append(
                AuditEvent(
                    rule_id=rule.id,
                    rule_version=rule.version,
                    deal_id=deal_id,
                    confidence=confidence,
                    input_refs=input_refs,
                    output_refs=[flag.ulid],
                    action_type="flag",
                )
            )
        return True

    def _build_adjustment(
        self,
        rule: Rule,
        node: dict[str, Any],
        ctx: Context,
        deal_id: str,
        confidence: float,
        input_refs: list[str],
    ) -> Adjustment | None:
        delta_amount: float = 0.0
        if rule.action.delta is not None:
            value = evaluate(rule.action.delta, ctx)
            if value is None:
                return None
            try:
                delta_amount = float(value)
            except (TypeError, ValueError):
                return None
        impact_estimate: float | None = None
        if rule.action.impact_estimate is not None:
            value = evaluate(rule.action.impact_estimate, ctx)
            if value is not None:
                try:
                    impact_estimate = float(value)
                except (TypeError, ValueError):
                    impact_estimate = None
        return Adjustment(
            deal_id=deal_id,
            line_item_ulid=str(node.get("ulid", "")),
            rule_id=rule.id,
            rule_version=rule.version,
            delta_amount=delta_amount,
            rationale=rule.rationale,
            confidence=confidence,
            ifrs_ref=rule.ifrs_ref,
            source_refs=input_refs,
            impact_estimate=impact_estimate,
        )

    def _build_flag(
        self,
        rule: Rule,
        node: dict[str, Any],
        deal_id: str,
        confidence: float,
        input_refs: list[str],
    ) -> Flag:
        return Flag(
            deal_id=deal_id,
            target_ulid=str(node.get("ulid", "")),
            rule_id=rule.id,
            rule_version=rule.version,
            category=rule.action.category or "unspecified",
            materiality=rule.action.materiality or "medium",
            confidence=confidence,
            recommended_verification=rule.action.recommended_verification or "",
            source_refs=input_refs,
        )
