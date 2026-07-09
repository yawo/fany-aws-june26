"""LangGraph router for the agent harness (AGENTS_05).

Graph nodes (AGENTS_05 scope):
    plan                 — decide which specialists are needed per statement/entity.
    dispatch             — fan-out: invoke each specialist (in-process, no docker).
    collect              — fan-in: gather every AgentResult into router state.
    aggregate_confidence — weighted combination of agent + rule + data-quality.
    finalise             — aggregate specialist outputs into AdjustedFinancials.

State is persisted per (deal, run) via the LangGraph checkpointer so a killed
run resumes from the last checkpoint without re-dispatching specialists that
already produced an AgentResult (resumability success criterion: no duplicate
adjustments/flags in the final output).
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, TypedDict, cast

from langgraph.graph import END, START, StateGraph

from fany_agents.confidence import aggregate_confidence
from fany_agents.protocol import AgentResult, SpecialistAgent, SpecialistRegistry

log = logging.getLogger("fany_agents.router")

SPECIALIST_TIMEOUT_SECONDS = int(os.environ.get("SPECIALIST_TIMEOUT_SECONDS", "300"))


#: Statement kinds -> specialist name routing (AGENTS_06 owns the specialists;
#: AGENTS_05 owns only the routing decision). Specialists not registered are
#: simply skipped, so a run with no specialists completes with a valid (empty)
#: AdjustedFinancials (success criterion).
STATEMENT_TO_SPECIALIST: dict[str, str] = {
    "bs": "balance_sheet",
    "pl": "expense",  # P&L routes to expense + revenue specialists
}


# Canonical line-item groups -> specialist names (plan node uses these).
CANONICAL_TO_SPECIALIST: dict[str, str] = {
    # revenue recognition
    "Revenue": "revenue",
    "RevenueFromContracts": "revenue",
    "DeferredRevenue": "revenue",
    # expense normalisation
    "OperatingExpense": "expense",
    "AdminExpense": "expense",
    "OtherExpense": "expense",
    "CostOfSales": "expense",
    "ResearchAndDevelopment": "expense",
    "DepreciationAndAmortisation": "expense",
    # working capital
    "TradeReceivables": "working_capital",
    "Inventories": "working_capital",
    "TradePayables": "working_capital",
    # balance sheet quality
    "Goodwill": "balance_sheet",
    "IntangibleAssets": "balance_sheet",
    "PropertyPlantEquipment": "balance_sheet",
    "PropertyPlantAndEquipment": "balance_sheet",
}


class RouterState(TypedDict, total=False):
    """Persisted router state for one run (LangGraph-checkpointable)."""

    deal_id: str
    run_id: str
    graph_slice: dict[str, Any]
    rule_adjustments: list[dict[str, Any]]
    rule_flags: list[dict[str, Any]]
    plan: dict[str, Any]  # {specialist: [line_item_ulids]}
    dispatched: list[str]
    results: dict[str, dict[str, Any]]
    failed_agents: list[str]
    confidence: float
    components: list[dict[str, Any]]
    adjusted_financials: dict[str, Any]
    status: str
    errors: list[str]
    metadata: dict[str, Any]


class RouterGraph:
    """Builds + compiles the LangGraph router state machine.

    Dependencies (specialist registry, harness for audit emission,
    checkpointer) are injected so tests stay hermetic. The compiled graph
    accepts a :class:`RouterState` and returns the final state with the
    ``adjusted_financials`` populated by the finalise node.
    """

    def __init__(
        self,
        *,
        registry: SpecialistRegistry,
        harness: Any | None = None,
        checkpointer: Any | None = None,
        progress_sink: Any | None = None,
    ) -> None:
        from langgraph.checkpoint.memory import MemorySaver

        self.registry = registry
        self.harness = harness
        self.checkpointer = checkpointer if checkpointer is not None else MemorySaver()
        # AGENTS_23: optional ``sink(run_id, stage, **detail)`` invoked as each
        # specialist completes, so the portal stage tracker advances mid-run.
        self.progress_sink = progress_sink
        self._app = self._build()

    # ----------------------------------------------------------- node fns
    def _plan(self, state: RouterState) -> RouterState:
        """Decide which specialists are needed per statement/entity.

        A specialist is needed when:
          - its statement kind appears in the graph (bs -> balance_sheet,
            pl -> expense + revenue), OR
          - a canonical line-item name maps to it.
        Management integrity runs whenever there are management statements or
        external signals (narrative-vs-numbers cross-check).
        """
        if state.get("plan"):
            # Already planned (resumed run) — keep the existing plan so we do
            # not re-dispatch specialists that already produced an AgentResult.
            return {}
        graph_slice = state.get("graph_slice", {})
        nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
        plan: dict[str, list[str]] = {}
        has_management = False
        for node in nodes:
            if not isinstance(node, dict):
                continue
            label = str(node.get("label") or "")
            if label == "ManagementStatement" or label == "ExternalSignal":
                has_management = True
                continue
            if label != "LineItem":
                continue
            # Statement-kind routing.
            statement_kind = str(node.get("statement_kind") or "")
            for specialist in self._specialists_for_statement(statement_kind):
                plan.setdefault(specialist, []).append(str(node.get("ulid", "")))
            # Canonical-name routing.
            canonical = str(node.get("canonical_ifrs") or "")
            specialist_for_canonical = CANONICAL_TO_SPECIALIST.get(canonical)
            if specialist_for_canonical:
                ulids = plan.setdefault(specialist_for_canonical, [])
                ulid = str(node.get("ulid", ""))
                if ulid and ulid not in ulids:
                    ulids.append(ulid)
        if has_management:
            plan.setdefault("management", [])
        return {"plan": plan, "status": "dispatching"}

    @staticmethod
    def _specialists_for_statement(statement_kind: str) -> list[str]:
        """Map a statement kind to the specialists that should look at it."""
        if statement_kind == "bs":
            return ["balance_sheet", "working_capital"]
        if statement_kind == "pl":
            return ["expense", "revenue"]
        if statement_kind == "cf":
            return ["working_capital"]
        return []

    def _dispatch(self, state: RouterState) -> RouterState:
        """Fan-out: invoke each specialist in-process (never docker).

        Idempotent on a resumed run: specialists already in ``results`` are
        skipped, so a killed run resumes from the last checkpoint without
        re-running or duplicating their outputs.
        """
        plan = state.get("plan", {})
        already = set(state.get("results", {}).keys())
        dispatched = list(state.get("dispatched", []))
        results: dict[str, dict[str, Any]] = dict(state.get("results", {}))
        failed: list[str] = list(state.get("failed_agents", []))
        errors: list[str] = list(state.get("errors", []))
        context = {
            "plan": plan,
            "deal_id": state.get("deal_id", ""),
            "run_id": state.get("run_id", ""),
            # AGENTS_24: the LLM tier the specialists should run in
            # ("fast_extract" for screening, "judgment" for a full deal). A
            # specialist reads this to pick its model; the router just carries it.
            "llm_category": state.get("metadata", {}).get("llm_category", "judgment"),
        }
        for specialist_name in plan:
            if specialist_name in already:
                continue
            agent = self.registry.get(specialist_name)
            if agent is None:
                # Specialist not registered — skip (success criterion: a run
                # with no specialists completes with a valid empty contract).
                results[specialist_name] = AgentResult(
                    agent_name=specialist_name,
                    confidence=0.8,
                    status="skipped",
                    rationale=f"no specialist registered for {specialist_name!r}",
                ).model_dump(mode="json")
                dispatched.append(specialist_name)
                self._emit(state, "agent.skipped", specialist=specialist_name)
                self._progress(
                    state,
                    "agents",
                    agent=specialist_name,
                    index=len(dispatched),
                    total=len(plan),
                    flags=[],
                )
                continue
            self._emit(state, "agent.dispatched", specialist=specialist_name)
            result = self._invoke_specialist(agent, state, context)
            results[specialist_name] = result.model_dump(mode="json")
            dispatched.append(specialist_name)
            # AGENTS_23 mid-run progress: this specialist is DONE while the rest
            # of the run is still going — its flags are the preliminary answer.
            self._progress(
                state,
                "agents",
                agent=specialist_name,
                index=len(dispatched),
                total=len(plan),
                flags=list(results[specialist_name].get("flags", []) or []),
            )
            if result.status == "failed":
                failed.append(specialist_name)
                self._emit(
                    state,
                    "agent.failed",
                    specialist=specialist_name,
                    error=result.error or "",
                )
            else:
                self._emit(
                    state,
                    "agent.completed",
                    specialist=specialist_name,
                    confidence=result.confidence,
                    adjustments=len(result.adjustments),
                    flags=len(result.flags),
                )
        return {
            "results": results,
            "dispatched": dispatched,
            "failed_agents": failed,
            "errors": errors,
            "status": "collecting",
        }

    def _invoke_specialist(
        self,
        agent: SpecialistAgent,
        state: RouterState,
        context: dict[str, Any],
    ) -> AgentResult:
        """Invoke one specialist with timeout, catching failures into a failed AgentResult."""
        agent_name = getattr(agent, "name", "unknown")
        try:
            coro = agent.run(
                deal_id=state.get("deal_id", ""),
                graph_slice=state.get("graph_slice", {}),
                rule_adjustments=state.get("rule_adjustments", []),
                rule_flags=state.get("rule_flags", []),
                context=context,
            )
            if asyncio.iscoroutine(coro):
                return cast(
                    AgentResult,
                    asyncio.get_event_loop().run_until_complete(
                        asyncio.wait_for(coro, timeout=SPECIALIST_TIMEOUT_SECONDS)
                    ),
                )
            return coro
        except TimeoutError:
            log.warning("specialist %s timed out after %ss", agent_name, SPECIALIST_TIMEOUT_SECONDS)
            return AgentResult(
                agent_name=agent_name,
                confidence=0.0,
                status="failed",
                error=f"timeout after {SPECIALIST_TIMEOUT_SECONDS}s",
                rationale=f"specialist {agent_name} timed out",
            )
        except Exception as exc:
            log.warning("specialist %s raised: %s", agent_name, exc)
            return AgentResult(
                agent_name=agent_name,
                confidence=0.0,
                status="failed",
                error=str(exc),
                rationale=f"specialist raised: {exc}",
            )

    def _collect(self, state: RouterState) -> RouterState:
        """Fan-in: normalise every AgentResult into router state."""
        results = state.get("results", {})
        # Normalise: ensure each entry is a dict with the AgentResult shape.
        normalised: dict[str, dict[str, Any]] = {}
        for name, raw in results.items():
            if isinstance(raw, AgentResult):
                normalised[name] = raw.model_dump(mode="json")
            elif isinstance(raw, dict):
                normalised[name] = raw
            else:
                normalised[name] = AgentResult(
                    agent_name=name, confidence=0.0, status="failed", error="malformed result"
                ).model_dump(mode="json")
        self._emit(state, "collect.completed", results=len(normalised))
        return {"results": normalised, "status": "finalising"}

    def _aggregate(self, state: RouterState) -> RouterState:
        """Aggregate confidence across agents + rules + data quality."""
        results = list(state.get("results", {}).values())
        confidence, components = aggregate_confidence(
            agent_results=results,
            rule_adjustments=state.get("rule_adjustments", []),
            rule_flags=state.get("rule_flags", []),
            graph_slice=state.get("graph_slice", {}),
        )
        self._emit(
            state,
            "confidence.aggregated",
            confidence=confidence,
            components=components,
        )
        return {"confidence": confidence, "components": components}

    def _finalise(self, state: RouterState) -> RouterState:
        """Aggregate specialist outputs into the AdjustedFinancials contract.

        Owned by AGENTS_05 (this is the contract definition + finalise node).
        Specialists produce ``AgentResult`` (intermediate); this node is the
        single place that produces ``AdjustedFinancials``.
        """
        from fany_config import AdjustedFinancials, AdjustmentLine, FlagLine, ReportedFinancials

        deal_id = state.get("deal_id", "")
        run_id = state.get("run_id", "")
        graph_slice = state.get("graph_slice", {})
        nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []

        reported_items = [
            {
                "ulid": str(n.get("ulid", "")),
                "canonical_ifrs": n.get("canonical_ifrs"),
                "reported_label": n.get("reported_label"),
                "value": n.get("value"),
                "currency": n.get("currency"),
                "statement_kind": n.get("statement_kind"),
            }
            for n in nodes
            if isinstance(n, dict) and n.get("label") == "LineItem"
        ]
        reported = ReportedFinancials(
            deal_id=deal_id,
            line_items=reported_items,
            ebitda=_sum_canonical(
                reported_items,
                {
                    "OperatingProfitEBIT",
                    "OperatingProfitOrLoss",
                    "EarningsBeforeInterestAndTax",
                    "EBITDA",
                },
            ),
            revenue=_sum_canonical(reported_items, {"Revenue", "RevenueFromContracts"}),
        )

        def _one_off(adj: dict[str, Any]) -> bool | None:
            # Structured classification: the producer (rule id token or the
            # specialist's own flag) decides, so downstream consumers never
            # have to parse the free-text rationale.
            if adj.get("one_off") is not None:
                return bool(adj["one_off"])
            return True if "one_off" in (adj.get("rule_id") or "") else None

        # Gather + dedupe adjustments/flags across all specialist results.
        adjustments: list[AdjustmentLine] = []
        flags: list[FlagLine] = []
        seen_adj: set[tuple[Any, ...]] = set()
        seen_flag: set[tuple[Any, ...]] = set()
        rule_versions: set[str] = set()

        # Carry rule outputs straight through (agent_name=None).
        for adj in state.get("rule_adjustments", []):
            line = AdjustmentLine(
                deal_id=deal_id,
                line_item_ulid=str(adj.get("line_item_ulid", "")),
                delta_amount=float(adj.get("delta_amount", 0.0)),
                rationale=str(adj.get("rationale", "")),
                confidence=float(adj.get("confidence", 0.0)),
                ifrs_ref=adj.get("ifrs_ref"),
                rule_id=adj.get("rule_id"),
                rule_version=adj.get("rule_version"),
                agent_name=None,
                source_refs=list(adj.get("source_refs", [])),
                impact_estimate=adj.get("impact_estimate"),
                one_off=_one_off(adj),
            )
            key = line.dedupe_key()
            if key in seen_adj:
                continue
            seen_adj.add(key)
            adjustments.append(line)
            if line.rule_version:
                rule_versions.add(line.rule_version)

        for flag in state.get("rule_flags", []):
            flag_line = FlagLine(
                deal_id=deal_id,
                target_ulid=str(flag.get("target_ulid", "")),
                category=str(flag.get("category", "unspecified")),
                materiality=str(flag.get("materiality", "medium")),
                confidence=float(flag.get("confidence", 0.0)),
                recommended_verification=str(flag.get("recommended_verification", "")),
                ifrs_ref=flag.get("ifrs_ref"),
                rule_id=flag.get("rule_id"),
                rule_version=flag.get("rule_version"),
                agent_name=None,
                source_refs=list(flag.get("source_refs", [])),
            )
            key = flag_line.dedupe_key()
            if key in seen_flag:
                continue
            seen_flag.add(key)
            flags.append(flag_line)
            if flag_line.rule_version:
                rule_versions.add(flag_line.rule_version)

        # Specialist-proposed adjustments/flags.
        results = state.get("results", {})
        for name, raw in results.items():
            if not isinstance(raw, dict):
                continue
            if raw.get("status") == "skipped":
                continue
            for adj in raw.get("adjustments", []) or []:
                line = AdjustmentLine(
                    deal_id=deal_id,
                    line_item_ulid=str(adj.get("line_item_ulid", "")),
                    delta_amount=float(adj.get("delta_amount", 0.0)),
                    rationale=str(adj.get("rationale", "")),
                    confidence=float(adj.get("confidence", 0.0)),
                    ifrs_ref=adj.get("ifrs_ref"),
                    rule_id=adj.get("rule_id"),
                    rule_version=adj.get("rule_version"),
                    agent_name=name,
                    source_refs=list(adj.get("source_refs", [])),
                    impact_estimate=adj.get("impact_estimate"),
                    one_off=_one_off(adj),
                )
                key = line.dedupe_key()
                if key in seen_adj:
                    continue
                seen_adj.add(key)
                adjustments.append(line)
                if line.rule_version:
                    rule_versions.add(line.rule_version)
            for flag in raw.get("flags", []) or []:
                flag_line = FlagLine(
                    deal_id=deal_id,
                    target_ulid=str(flag.get("target_ulid", "")),
                    category=str(flag.get("category", "unspecified")),
                    materiality=str(flag.get("materiality", "medium")),
                    confidence=float(flag.get("confidence", 0.0)),
                    recommended_verification=str(flag.get("recommended_verification", "")),
                    ifrs_ref=flag.get("ifrs_ref"),
                    rule_id=flag.get("rule_id"),
                    rule_version=flag.get("rule_version"),
                    agent_name=name,
                    source_refs=list(flag.get("source_refs", [])),
                )
                key = flag_line.dedupe_key()
                if key in seen_flag:
                    continue
                seen_flag.add(key)
                flags.append(flag_line)
                if flag_line.rule_version:
                    rule_versions.add(flag_line.rule_version)

        # Adjusted = reported + adjustment deltas applied per line item.
        adjusted_items = _apply_deltas(reported_items, adjustments)
        adjusted = ReportedFinancials(
            deal_id=deal_id,
            line_items=adjusted_items,
            ebitda=_sum_canonical(
                adjusted_items,
                {
                    "OperatingProfitEBIT",
                    "OperatingProfitOrLoss",
                    "EarningsBeforeInterestAndTax",
                    "EBITDA",
                },
            ),
            revenue=_sum_canonical(adjusted_items, {"Revenue", "RevenueFromContracts"}),
        )

        failed = bool(state.get("failed_agents", []))
        status = "partial" if failed else "completed"
        confidence = float(state.get("confidence", 0.0))

        contract = AdjustedFinancials(
            deal_id=deal_id,
            run_id=run_id,
            status=status,
            reported=reported,
            adjustments=adjustments,
            adjusted=adjusted,
            flags=flags,
            confidence=confidence,
            rule_versions=sorted(rule_versions),
            components=list(state.get("components", [])),
        )
        payload = contract.model_dump(mode="json")
        self._emit(
            state,
            "finalise.completed",
            status=status,
            confidence=confidence,
            adjustments=len(adjustments),
            flags=len(flags),
        )
        return {"adjusted_financials": payload, "status": status}

    # ----------------------------------------------------------- helpers
    def _progress(self, state: RouterState, stage: str, **detail: Any) -> None:
        if self.progress_sink is None:
            return
        try:
            self.progress_sink(state.get("run_id", ""), stage, **detail)
        except Exception:  # pragma: no cover - progress must never break a run
            log.warning("progress sink failed for stage %s", stage, exc_info=True)

    def _emit(self, state: RouterState, event: str, **extra: Any) -> None:
        if self.harness is None:
            return
        self.harness.emit(
            {
                "event": event,
                "run_id": state.get("run_id", ""),
                "deal_id": state.get("deal_id", ""),
                **extra,
            }
        )

    # ----------------------------------------------------------- compile
    def _build(self) -> Any:
        graph = StateGraph(RouterState)
        graph.add_node("plan", self._plan)
        graph.add_node("dispatch", self._dispatch)
        graph.add_node("collect", self._collect)
        graph.add_node("aggregate_confidence", self._aggregate)
        graph.add_node("finalise", self._finalise)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "dispatch")
        graph.add_edge("dispatch", "collect")
        graph.add_edge("collect", "aggregate_confidence")
        graph.add_edge("aggregate_confidence", "finalise")
        graph.add_edge("finalise", END)
        return graph.compile(checkpointer=self.checkpointer)

    def run(
        self,
        *,
        deal_id: str,
        run_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]] | None = None,
        rule_flags: list[dict[str, Any]] | None = None,
        llm_category: str = "judgment",
    ) -> RouterState:
        """Invoke the router graph for one run; return the final state."""
        initial: RouterState = {
            "deal_id": deal_id,
            "run_id": run_id,
            "graph_slice": graph_slice,
            "rule_adjustments": list(rule_adjustments or []),
            "rule_flags": list(rule_flags or []),
            "plan": {},
            "dispatched": [],
            "results": {},
            "failed_agents": [],
            "confidence": 0.0,
            "components": [],
            "adjusted_financials": {},
            "status": "planning",
            "errors": [],
            "metadata": {
                "specialist_timeout_seconds": SPECIALIST_TIMEOUT_SECONDS,
                "llm_category": llm_category,
            },
        }
        config = {"configurable": {"thread_id": f"router:{deal_id}:{run_id}"}}
        result: RouterState = self._app.invoke(initial, config=config)
        return result


def _sum_canonical(items: list[dict[str, Any]], canonicals: set[str]) -> float | None:
    total = 0.0
    found = False
    for item in items:
        if item.get("canonical_ifrs") in canonicals:
            value = item.get("value")
            if isinstance(value, int | float):
                total += float(value)
                found = True
    return total if found else None


def _apply_deltas(
    reported_items: list[dict[str, Any]],
    adjustments: list[Any],
) -> list[dict[str, Any]]:
    """Apply adjustment deltas to reported line items (non-destructive)."""
    by_ulid: dict[str, dict[str, Any]] = {
        str(item.get("ulid", "")): dict(item) for item in reported_items
    }
    for adj in adjustments:
        ulid = getattr(adj, "line_item_ulid", None) or ""
        delta = getattr(adj, "delta_amount", 0.0)
        if ulid and ulid in by_ulid:
            base = by_ulid[ulid].get("value")
            if isinstance(base, int | float):
                by_ulid[ulid]["value"] = float(base) + float(delta)
            else:
                by_ulid[ulid]["value"] = float(delta)
    return list(by_ulid.values())


__all__ = ["RouterGraph", "RouterState"]
