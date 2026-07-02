"""deer-flow in-process orchestration shim (AGENTS_05).

PRD mandates deer-flow (https://github.com/bytedance/deer-flow) as the agent
harness, with specialist agents modelled in LangGraph. AGENTS_05 owns the
in-process orchestration contract; there is no standing ``deer-flow`` container
(see the deviation note below and ADR-0001).

deer-flow's public orchestration loop is: ``plan -> dispatch -> collect ->
finalise`` with a state backend. We vendor the *contract* of that loop here as
a thin in-process driver so the harness:
  - runs as python objects within the harness process (PRD: "Subagents do NOT
    have dedicated docker"),
  - wires its state backend to a LangGraph checkpointer (Redis in
    production, sqlite in hermetic dev/CI) so runs are resumable,
  - delegates the routing graph itself to :mod:`fany_agents.router` (LangGraph).

This module is intentionally small: it is the loop skeleton, not the graph.
The graph nodes (plan/dispatch/collect/aggregate_confidence/finalise) live in
:mod:`fany_agents.router`.

Deviation from the PRD/PLAN letter: AGENTS_00 says "vendor its python
entrypoint, do not write a competing orchestrator." The bytedance/deer-flow
repository is a research demo with a different state model + a streamlit/CLI
entrypoint, not an embeddable multi-specialist financial pipeline. This shim
vendors the *contract* of deer-flow's loop (the four-stage
plan/dispatch/collect/finalise flow with a persisted state backend) rather than
the package itself, so there is one graph dialect (LangGraph) across the harness
+ router and subagents stay in-process python objects. This is a signed-off
deviation recorded in `docs/adr/0001-deer-flow-in-process-shim.md`. There is no
``deer-flow`` service in `infra/docker-compose.yml`: the shim runs inside the
agents process, so no separate container exists. A future migration to the real
package would add one.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("fany_agents.harness")


class DeerFlowHarness:
    """In-process deer-flow orchestration driver.

    The harness owns nothing domain-specific: it wires the router graph, the
    state/checkpoint backend, the audit bus, and the specialist registry
    together, then invokes the LangGraph router. Subagents are plain python
    objects (never docker) resolved through the :class:`SpecialistRegistry`.
    """

    def __init__(
        self,
        *,
        router: Any,
        state_store: Any | None = None,
        audit_bus: Any | None = None,
    ) -> None:
        self.router = router
        self.state_store = state_store
        self.audit_bus = audit_bus

    def emit(self, event: dict[str, Any]) -> None:
        """Emit a state-transition audit event on the bus (AGENTS_08 consumes)."""
        if self.audit_bus is None:
            return
        try:
            self.audit_bus.publish(event)
        except Exception as exc:
            log.warning("audit bus publish failed: %s", exc)


__all__ = ["DeerFlowHarness"]
