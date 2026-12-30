"""Harness runner: starts a pipeline run and drives it to completion (AGENTS_05).

``POST /agents/run?deal_id=...`` starts a pipeline here; ``GET /agents/runs/{id}``
returns state from :class:`RunStore`. The runner wires the deer-flow harness
(loop skeleton), the LangGraph router (the graph), the state store, and the
specialist registry together, then invokes the router.

State is resumable: a killed run resumes from the last LangGraph checkpoint.
The runner re-uses the existing ``RunState`` envelope (idempotent: a resumed
run does not re-dispatch specialists that already produced an AgentResult, so
no duplicate adjustments/flags in the final output).
"""

from __future__ import annotations

import logging
from typing import Any

from fany_agents.harness.audit import AuditBus, NullAuditBus
from fany_agents.harness.checkpointer import build_checkpointer
from fany_agents.harness.deerflow import DeerFlowHarness
from fany_agents.harness.state import RunState, RunStore
from fany_agents.router import InMemorySpecialistRegistry, RouterGraph

log = logging.getLogger("fany_agents.runner")


class AgentsRunner:
    """Orchestrates router dispatch + state transitions + audit emission.

    The single entry point for the HTTP API. Keeping one runner means there
    is one place that emits state-transition audit events and one place that
    owns the resumability contract.
    """

    def __init__(
        self,
        *,
        registry: InMemorySpecialistRegistry | None = None,
        run_store: RunStore | None = None,
        audit_bus: AuditBus | None = None,
        checkpointer: Any | None = None,
        rules_runner: Any | None = None,
        graph_client: Any | None = None,
        reconciliation_loader: Any | None = None,
    ) -> None:
        self.registry = registry or InMemorySpecialistRegistry()
        if run_store is not None:
            self.run_store = run_store
        else:
            import os

            from fany_agents.harness.state import get_run_store

            # FULL_REVIEW_1 G1: only persist runs when AGENTS_DATABASE_URL is
            # explicitly set (production compose sets it). Do NOT fall back to
            # the shared POSTGRES_DSN here — hermetic tests set POSTGRES_DSN to
            # a real-looking value but have no agent_runs table, so falling
            # back would crash every run. The compose file sets
            # AGENTS_DATABASE_URL explicitly for production.
            dsn = os.environ.get("AGENTS_DATABASE_URL")
            self.run_store = get_run_store(dsn)
        self.audit_bus: AuditBus = audit_bus or NullAuditBus()
        self.checkpointer = checkpointer
        self.rules_runner = rules_runner
        self.graph_client = graph_client
        # M7 wiring: callable(deal_id) -> list of {document_id, filename,
        # extraction} workbook payloads from ingestion. None = feed not
        # configured (dev/hermetic): reconciliation stays not_assessed.
        self.reconciliation_loader = reconciliation_loader

    # ----------------------------------------------------------- public
    def start_run(
        self,
        deal_id: str,
        *,
        graph_slice: dict[str, Any] | None = None,
        rule_adjustments: list[dict[str, Any]] | None = None,
        rule_flags: list[dict[str, Any]] | None = None,
        run_id: str | None = None,
        organization_id: str | None = None,
        deal_credit_fraction: float = 1.0,
        llm_category: str = "judgment",
        product: str | None = None,
        progress_sink: Any | None = None,
        diligence: Any | None = None,
    ) -> RunState:
        """Start (or resume) a run for ``deal_id``; drive it to completion.

        ``deal_credit_fraction`` (AGENTS_24) is the billing cost of this run —
        1.0 for a full deal, 0.1 for a screening pass — carried on the
        ``run.finished`` event so the billing consumer debits the right amount.
        ``llm_category`` (AGENTS_24) is the LLM tier the specialists run in
        ("fast_extract" for screening, "judgment" for a full deal); it rides the
        router state metadata into each specialist's context.
        ``product`` (AGENTS_28) is the priced line ("screening" | "full") this
        run bills against — the API layer passes its authoritative run mode.
        When omitted it is inferred from ``llm_category`` (a cost tier, not a
        product, so explicit is better).
        ``progress_sink`` (AGENTS_23) is a ``sink(run_id, stage, **detail)``
        callable invoked *while the run executes* — upstream stages once inputs
        are resolved, then one ``agents`` event per specialist as it completes
        (with its flags, so preliminary flags surface before run completion).
        """
        from fany_config import new_id

        run_id = run_id or str(new_id())
        state = self.run_store.create(run_id, deal_id)
        # DD M2: snapshot the validated diligence request before execution so
        # later settings changes never rewrite this run's context.
        diligence_snapshot: dict[str, Any] | None = None
        if diligence is not None:
            from fany_config import DiligenceRequest

            req = (
                diligence
                if isinstance(diligence, DiligenceRequest)
                else DiligenceRequest.model_validate(diligence)
            )
            diligence_snapshot = req.model_dump(mode="json")
            state.diligence_request = diligence_snapshot
            self.run_store.update(run_id, diligence_request=diligence_snapshot)
        state.record_transition("run.started", deal_id=deal_id)
        self.audit_bus.publish({"event": "run.started", "run_id": run_id, "deal_id": deal_id})

        # Resolve inputs: graph slice from the graph service, rule outputs from
        # the rules service, unless the caller supplied them (tests/fixtures).
        try:
            if graph_slice is None:
                graph_slice = self._load_graph_slice(deal_id)
                if not any(
                    isinstance(n, dict) and n.get("label") == "LineItem"
                    for n in graph_slice.get("nodes", [])
                ):
                    # Nothing to analyse (documents not extracted yet, or no
                    # statements in them). Fail visibly: a "completed" run here
                    # published run.finished, and billing debited a deal credit
                    # for an empty analysis.
                    nodes = graph_slice.get("nodes", [])
                    error = (
                        "no financial statements extracted for this deal yet "
                        f"(graph slice: {len(nodes)} nodes, 0 LineItem)"
                    )
                    self._record_failure(state, "failed", error)
                    return state
            if rule_adjustments is None or rule_flags is None:
                loaded = self._load_rule_outputs(deal_id, graph_slice)
                rule_adjustments = rule_adjustments if rule_adjustments is not None else loaded[0]
                rule_flags = rule_flags if rule_flags is not None else loaded[1]
        except Exception as exc:
            log.exception("run %s: inputs unavailable", run_id)
            self._record_failure(state, "interrupted", f"inputs unavailable: {exc}")
            raise

        state.graph_slice = graph_slice
        state.rule_adjustments = rule_adjustments
        state.rule_flags = rule_flags
        state.status = "dispatching"
        self.run_store.update(
            run_id,
            graph_slice=graph_slice,
            rule_adjustments=rule_adjustments,
            rule_flags=rule_flags,
            status="dispatching",
        )
        # AGENTS_23 mid-run progress: the upstream stages are genuinely done at
        # this point (slice + rule outputs resolved), and the router emits one
        # event per specialist as it completes — these are live, not a replay.
        if progress_sink is not None:
            for stage in ("ingested", "extracted", "linked"):
                progress_sink(run_id, stage, deal_id=deal_id)

        # AGENTS_28: tag every LLM call this run makes (specialists, output,
        # graph, Q&A) with the run/deal/org/product so gross margin per deal is
        # measurable. Product = the priced line: screening vs full.
        from fany_llm import bind_run

        product = product or ("screening" if llm_category == "fast_extract" else "full")
        try:
            with bind_run(
                run_id=run_id,
                deal_id=deal_id,
                org_id=organization_id,
                product=product,
            ):
                final_state = self._run_router(
                    state, llm_category=llm_category, progress_sink=progress_sink
                )
            adjusted = final_state.get("adjusted_financials") or {}
            confidence = float(final_state.get("confidence", 0.0))
            status = str(final_state.get("status", "completed"))
            if not final_state.get("dispatched"):
                # Zero agents dispatched is never a success: the plan matched
                # nothing (e.g. only notes-kind line items with unmapped
                # canonical names). Fail visibly with diagnostics instead of
                # completing an empty analysis (and billing it).
                line_items = [
                    n
                    for n in graph_slice.get("nodes", [])
                    if isinstance(n, dict) and n.get("label") == "LineItem"
                ]
                kinds = sorted({str(n.get("statement_kind") or "?") for n in line_items})
                canonicals = sorted(
                    {str(n.get("canonical_ifrs") or "?") for n in line_items}
                )[:10]
                error = (
                    "no specialist dispatched: plan matched no line item "
                    f"({len(line_items)} LineItem nodes, statement_kinds={kinds}, "
                    f"canonical_ifrs={canonicals})"
                )
                state.dispatched = []
                state.failed_agents = list(final_state.get("failed_agents", []))
                self._record_failure(state, "failed", error)
                return state
            state.adjusted_financials = adjusted
            state.confidence = confidence
            state.dispatched = list(final_state.get("dispatched", []))
            state.failed_agents = list(final_state.get("failed_agents", []))
            self.run_store.update(
                run_id,
                adjusted_financials=adjusted,
                confidence=confidence,
                dispatched=state.dispatched,
                failed_agents=state.failed_agents,
            )
            if diligence_snapshot is not None:
                state.diligence_result = self._run_diligence(
                    state=state,
                    request_snapshot=diligence_snapshot,
                    graph_slice=graph_slice,
                    progress_sink=progress_sink,
                )
                self.run_store.update(run_id, diligence_result=state.diligence_result)
            finished = self.run_store.finish(run_id, status)
            state.record_transition("run.finished", status=status, confidence=confidence)
            self.audit_bus.publish(
                {
                    "event": "run.finished",
                    "run_id": run_id,
                    "deal_id": deal_id,
                    "status": status,
                    "confidence": confidence,
                    "organization_id": organization_id,
                    "deal_credit_fraction": deal_credit_fraction,
                    # AGENTS_28 margin guard: the run's attributed LLM spend
                    # (None when cost tracking is off) + its priced line, so
                    # the billing consumer can alert on a margin breach.
                    "product": product,
                    "llm_cost_usd": self._run_llm_cost(run_id),
                }
            )
            self._emit_models_used(run_id=run_id, deal_id=deal_id)
            state.status = status
            if finished is not None:
                state.finished_at = finished.finished_at
        except Exception as exc:
            log.exception("run %s failed", run_id)
            self._record_failure(state, "interrupted", str(exc))
            raise
        return state

    def _record_failure(self, state: RunState, status: str, error: str) -> None:
        """Persist a failure reason everywhere it is read: payload + transitions.

        Order matters: record the transition and error on the state BEFORE
        finish() persists it — the old order persisted first, so the payload
        carried status=failed with no error and no run.failed transition.
        """
        log.warning("run %s %s: %s", state.run_id, status, error)
        state.error = error
        state.status = status
        state.record_transition(f"run.{status}", error=error)
        self.run_store.update(
            state.run_id,
            error=error,
            status=status,
            transitions=list(state.transitions),
            dispatched=list(state.dispatched),
            failed_agents=list(state.failed_agents),
        )
        finished = self.run_store.finish(state.run_id, status)
        if finished is not None:
            state.finished_at = finished.finished_at
        self.audit_bus.publish(
            {
                "event": f"run.{status}",
                "run_id": state.run_id,
                "deal_id": state.deal_id,
                "error": error,
            }
        )

    def _run_diligence(
        self,
        *,
        state: RunState,
        request_snapshot: dict[str, Any],
        graph_slice: dict[str, Any],
        progress_sink: Any | None = None,
    ) -> dict[str, Any]:
        """Execute diligence workstreams (DD M3); failure stays partial.

        A diligence failure yields a failed diligence stage without changing
        the legacy agent-run status or adjusted financials.
        """
        try:
            from fany_agents.diligence.runner import execute_diligence

            # DD M12 rollout flags from operator Settings; fail closed to
            # the base pair if settings are unavailable.
            try:
                from fany_config import get_settings

                enabled = get_settings().diligence_enabled_workstreams()
            except Exception:
                enabled = frozenset({"data_room", "financial_dd"})
            result = execute_diligence(
                request_snapshot=request_snapshot,
                deal_id=state.deal_id,
                run_id=state.run_id,
                adjusted_financials=state.adjusted_financials,
                graph_slice=graph_slice,
                progress_sink=progress_sink,
                reconciliation=self._load_reconciliation(state, request_snapshot),
                enabled_workstreams=enabled,
            )
            return result.model_dump(mode="json")
        except Exception as exc:
            log.exception("diligence failed for run %s", state.run_id)
            from fany_config import DiligenceRequest, DiligenceResult, StageStatus
            from fany_config.diligence import DiligenceStage, WorkstreamId

            req = DiligenceRequest.model_validate(request_snapshot)
            return DiligenceResult(
                workflow=req.workflow,
                context_snapshot=req.context,
                stages=[
                    DiligenceStage(
                        stage_id="diligence:financial_dd",
                        workstream=WorkstreamId.FINANCIAL_DD,
                        status=StageStatus.FAILED,
                        reason=f"diligence execution failed: {exc}",
                    )
                ],
            ).model_dump(mode="json")

    def _load_reconciliation(self, state: RunState, request_snapshot: dict[str, Any]) -> Any | None:
        """M7 production wiring: ingestion workbook records -> assessment.

        Unconfigured loader (dev/hermetic) -> ``None`` = not assessed,
        legacy behaviour unchanged. A configured loader that fails yields
        a fail-closed low-reliability assessment (conditional downstream),
        never a silent un-gated run. A deal with no workbook evidence is
        also ``None``: absence of workbooks is not a failed tie-out.
        """
        if self.reconciliation_loader is None:
            return None
        from fany_agents.diligence.reconciliation_feed import (
            build_reconciliation,
            unavailable_assessment,
        )

        try:
            documents = self.reconciliation_loader(state.deal_id)
            context = request_snapshot.get("context") or {}
            periods = context.get("periods") if isinstance(context, dict) else None
            return build_reconciliation(
                list(documents or []),
                expected_periods=list(periods) if isinstance(periods, list) else None,
            )
        except Exception as exc:
            log.exception(
                "reconciliation feed failed for run %s; gating as low reliability",
                state.run_id,
            )
            return unavailable_assessment(str(exc))

    def _run_llm_cost(self, run_id: str) -> float | None:
        """The run's attributed LLM spend in USD (None when tracking is off)."""
        try:
            from fany_llm import get_tracker

            tracker = get_tracker()
            if tracker is None:
                return None
            # Filter pushed to the source: one run's rows, not the whole log.
            return tracker.cost_by_run(run_id).get(run_id)
        except Exception as exc:  # never fail a run over a billing annotation
            log.warning("run cost lookup failed for run %s: %s", run_id, exc)
            return None

    def _emit_models_used(self, *, run_id: str, deal_id: str | None) -> None:
        """Record the run's real LLM model IDs into the audit trail (AGENTS_30).

        The cost tracker knows exactly which model ran per category; audit rows
        carry component *versions*, not model strings. Emitting one canonical
        AuditEvent with the literal ``models_by_category`` lets the EU AI Act
        disclosure annex name what actually ran instead of falling back to
        versions. No-op when cost tracking is off (tracker unset) — the annex
        fallback still produces a defensible answer.
        """
        try:
            from datetime import UTC, datetime

            from fany_config import AuditEvent, AuditEventType
            from fany_llm import get_tracker

            tracker = get_tracker()
            if tracker is None:
                return
            models = tracker.models_by_category(run_id=run_id)
            if not models:
                return
            event = AuditEvent(
                ts=datetime.now(UTC).isoformat(),
                event=AuditEventType.AGENT_COMPLETED,
                actor="fany.agents.harness",
                deal_id=deal_id,
                extra={"run_id": run_id, "models_by_category": models},
            )
            self.audit_bus.publish(event.to_audit_row())
        except Exception as exc:  # never fail a run over an audit annotation
            log.warning("model-usage audit emit failed for run %s: %s", run_id, exc)

    def get_run(self, run_id: str) -> RunState | None:
        return self.run_store.get(run_id)

    # ----------------------------------------------------------- internals
    def _run_router(
        self,
        state: RunState,
        *,
        llm_category: str = "judgment",
        progress_sink: Any | None = None,
    ) -> dict[str, Any]:
        checkpointer = self.checkpointer
        if checkpointer is None:
            checkpointer = build_checkpointer()
        harness = DeerFlowHarness(router=None, state_store=self.run_store, audit_bus=self.audit_bus)
        router = RouterGraph(
            registry=self.registry,
            harness=harness,
            checkpointer=checkpointer,
            progress_sink=progress_sink,
        )
        final = router.run(
            deal_id=state.deal_id,
            run_id=state.run_id,
            graph_slice=state.graph_slice,
            rule_adjustments=state.rule_adjustments,
            rule_flags=state.rule_flags,
            llm_category=llm_category,
        )
        result: dict[str, Any] = {str(k): v for k, v in final.items()}
        return result

    def _load_graph_slice(self, deal_id: str) -> dict[str, Any]:
        """Fetch the deal's graph slice from the graph service (AGENTS_02).

        In hermetic tests the caller injects ``graph_slice`` directly; this
        path runs only against a live graph service.
        """
        if self.graph_client is None:
            return {"nodes": [], "edges": []}
        slice_result: dict[str, Any] = self.graph_client.query(deal_id=deal_id, depth=3, limit=500)
        return slice_result

    def _load_rule_outputs(
        self, deal_id: str, graph_slice: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Evaluate the active rules release against the graph slice.

        Delegates to the rules runner (AGENTS_04). In hermetic tests the
        caller injects rule outputs directly.
        """
        if self.rules_runner is None:
            return [], []
        result = self.rules_runner.run(deal_id, graph_slice)
        if isinstance(result, dict):  # the rules service's JSON (POST /rules/run)
            return list(result.get("adjustments", [])), list(result.get("flags", []))
        adjustments = [a.model_dump(mode="json") for a in result.adjustments]
        flags = [f.model_dump(mode="json") for f in result.flags]
        return adjustments, flags


__all__ = ["AgentsRunner"]
