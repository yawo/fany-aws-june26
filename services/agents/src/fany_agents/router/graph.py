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
    "NetRevenue": "revenue",
    "SalesRevenue": "revenue",
    "ContractLiabilities": "revenue",
    # expense normalisation
    "OtherOperatingExpense": "expense",
    "AdministrativeExpense": "expense",
    "CostOfSales": "expense",
    "ResearchAndDevelopmentExpense": "expense",
    "RestructuringExpense": "expense",
    "DepreciationAndAmortisation": "expense",
    # working capital
    "TradeReceivables": "working_capital",
    "Inventories": "working_capital",
    "TradePayables": "working_capital",
    # balance sheet quality
    "Goodwill": "balance_sheet",
    "IntangibleAssets": "balance_sheet",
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
        log.info(
            "run %s plan: %s (nodes=%d)",
            state.get("run_id", ""),
            {k: len(v) for k, v in plan.items()},
            len(nodes),
        )
        if not plan:
            log.warning(
                "run %s plan is EMPTY: no specialist matched (nodes=%d)",
                state.get("run_id", ""),
                len(nodes),
            )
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
        from fany_config import AdjustedFinancials, ReportedFinancials
        from fany_config.financials import summarise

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
                "period": n.get("period"),
                "source_document_ulid": n.get("source_document_ulid"),
                "page": n.get("page"),
            }
            for n in nodes
            if isinstance(n, dict) and n.get("label") == "LineItem"
        ]

        # Rule outputs first (agent_name=None), then each specialist's. A
        # specialist that re-emits a rule's adjustment/flag (with evidence
        # attached) supersedes the bare rule copy instead of doubling it.
        sources: list[tuple[str | None, list[Any], list[Any]]] = [
            (None, state.get("rule_adjustments", []), state.get("rule_flags", []))
        ]
        for name, raw in state.get("results", {}).items():
            if isinstance(raw, dict) and raw.get("status") != "skipped":
                sources.append((name, raw.get("adjustments") or [], raw.get("flags") or []))
        adj_by_key: dict[tuple[Any, ...], Any] = {}
        flag_by_key: dict[tuple[Any, ...], Any] = {}
        for agent_name, raw_adjs, raw_flags in sources:
            for adj in raw_adjs:
                line = _adjustment_line(deal_id, adj, agent_name)
                key = (line.line_item_ulid, line.rule_id) if line.rule_id else line.dedupe_key()
                if key not in adj_by_key or agent_name is not None:
                    adj_by_key[key] = line
            for flag in raw_flags:
                flag_line = _flag_line(deal_id, flag, agent_name)
                key = (
                    (flag_line.target_ulid, flag_line.rule_id)
                    if flag_line.rule_id
                    else flag_line.dedupe_key()
                )
                held = flag_by_key.get(key)
                if (
                    held is None
                    or (agent_name is not None and held.agent_name is None)
                    or (agent_name is not None and _flag_rank(flag_line) > _flag_rank(held))
                ):
                    flag_by_key[key] = flag_line
        # A line item is added back by at most one rule: two rules matching the
        # same expense line must not double the add-back in the bridge.
        adjustments = []
        added_back: set[str] = set()
        for line in adj_by_key.values():
            if line.rule_id:
                if line.line_item_ulid in added_back:
                    continue
                added_back.add(line.line_item_ulid)
            adjustments.append(line)
        # One red flag per (target, category): two rules (or a rule and a
        # specialist) raising the same concern on the same evidence collapse
        # to the most severe, most confident one.
        best: dict[tuple[str, str], Any] = {}
        for flag_line in flag_by_key.values():
            key = (flag_line.target_ulid, flag_line.category)
            held = best.get(key)
            if held is None or _flag_rank(flag_line) > _flag_rank(held):
                best[key] = flag_line
        flags = list(best.values())
        rule_versions = {x.rule_version for x in [*adjustments, *flags] if x.rule_version}

        reported_view, adjusted_view = summarise(reported_items, adjustments)
        reported = ReportedFinancials(deal_id=deal_id, **reported_view)
        adjusted = ReportedFinancials(deal_id=deal_id, **adjusted_view)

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


_MATERIALITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _flag_rank(flag: Any) -> tuple[int, float]:
    return (_MATERIALITY_RANK.get(str(flag.materiality).lower(), 1), float(flag.confidence))


def _one_off(adj: dict[str, Any]) -> bool | None:
    # Structured classification: the producer (rule id token or the
    # specialist's own flag) decides, so downstream consumers never have to
    # parse the free-text rationale.
    if adj.get("one_off") is not None:
        return bool(adj["one_off"])
    return True if "one_off" in (adj.get("rule_id") or "") else None


def _adjustment_line(deal_id: str, adj: dict[str, Any], agent_name: str | None) -> Any:
    from fany_config import AdjustmentLine

    return AdjustmentLine(
        deal_id=deal_id,
        line_item_ulid=str(adj.get("line_item_ulid", "")),
        delta_amount=float(adj.get("delta_amount", 0.0)),
        rationale=str(adj.get("rationale", "")),
        confidence=float(adj.get("confidence", 0.0)),
        ifrs_ref=adj.get("ifrs_ref"),
        rule_id=adj.get("rule_id"),
        rule_version=adj.get("rule_version"),
        agent_name=agent_name,
        source_refs=list(adj.get("source_refs", [])),
        impact_estimate=adj.get("impact_estimate"),
        one_off=_one_off(adj),
    )


def _flag_line(deal_id: str, flag: dict[str, Any], agent_name: str | None) -> Any:
    from fany_config import FlagLine

    return FlagLine(
        deal_id=deal_id,
        target_ulid=str(flag.get("target_ulid", "")),
        category=str(flag.get("category", "unspecified")),
        materiality=str(flag.get("materiality", "medium")),
        confidence=float(flag.get("confidence", 0.0)),
        recommended_verification=str(flag.get("recommended_verification", "")),
        ifrs_ref=flag.get("ifrs_ref"),
        rule_id=flag.get("rule_id"),
        rule_version=flag.get("rule_version"),
        agent_name=agent_name,
        source_refs=list(flag.get("source_refs", [])),
    )


__all__ = ["RouterGraph", "RouterState"]
