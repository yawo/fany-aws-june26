"""fany-agents: agent harness + router + confidence aggregation (Layer 3, AGENTS_05).

Owns the deer-flow in-process orchestration driver, the LangGraph router
(plan/dispatch/collect/aggregate_confidence/finalise), the resumable Run
abstraction, confidence aggregation, and the AdjustedFinancials finalise node.

Specialist agent implementations live in AGENTS_06 (``services/agents/specialists``);
this package owns the harness + router + state machine + confidence aggregation +
the contract. The AdjustedFinancials contract itself lives in ``fany-config`` so
AGENTS_07/09 import it without depending on the agents service.

Public surface:
    SpecialistAgent / SpecialistRegistry — protocol AGENTS_06 implements.
    AgentResult / Adjustment / Flag      — intermediate specialist output contract.
    AgentsRunner                          — starts + drives + resumes a run.
    RouterGraph                           — the LangGraph router.
    InMemorySpecialistRegistry            — specialist lookup used by dispatch.
    create_app                            — FastAPI app (POST /agents/run, GET /agents/runs/{id}).
"""

from __future__ import annotations

from fany_agents.api import create_app
from fany_agents.confidence import (
    DEFAULT_WEIGHTS,
    aggregate_confidence,
    data_quality_signal,
    rule_confidence,
)
from fany_agents.harness import (
    AgentsRunner,
    AuditBus,
    CapturingAuditBus,
    DeerFlowHarness,
    NullAuditBus,
    RedisStreamAuditBus,
    RunState,
    RunStore,
    build_checkpointer,
    build_sqlite_checkpointer,
    get_run_store,
)
from fany_agents.protocol import (
    Adjustment,
    AgentResult,
    Flag,
    SpecialistAgent,
    SpecialistRegistry,
)
from fany_agents.router import InMemorySpecialistRegistry, RouterGraph, RouterState
from fany_agents.specialists import (
    SPECIALIST_NAMES,
    BalanceSheetQualitySpecialist,
    ExpenseNormalisationSpecialist,
    ManagementIntegritySpecialist,
    RevenueRecognitionSpecialist,
    WorkingCapitalSpecialist,
    default_registry,
)

__all__ = [
    "Adjustment",
    "AgentResult",
    "AgentsRunner",
    "AuditBus",
    "CapturingAuditBus",
    "DEFAULT_WEIGHTS",
    "DeerFlowHarness",
    "Flag",
    "InMemorySpecialistRegistry",
    "NullAuditBus",
    "RedisStreamAuditBus",
    "RouterGraph",
    "RouterState",
    "BalanceSheetQualitySpecialist",
    "ExpenseNormalisationSpecialist",
    "ManagementIntegritySpecialist",
    "RevenueRecognitionSpecialist",
    "SPECIALIST_NAMES",
    "WorkingCapitalSpecialist",
    "default_registry",
    "RunState",
    "RunStore",
    "SpecialistAgent",
    "SpecialistRegistry",
    "aggregate_confidence",
    "build_checkpointer",
    "build_sqlite_checkpointer",
    "create_app",
    "data_quality_signal",
    "get_run_store",
    "rule_confidence",
]
