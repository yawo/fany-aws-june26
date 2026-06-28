"""Assumptions log + scenarios + audit bus (AGENTS_07).

Every assumption (growth rate, WACC component, exit multiple, leverage ratio)
is recorded with a rationale + source ref so the audit trail (AGENTS_08) can
defend every model output back to its inputs. A scenario names the single
driving assumption it perturbs and carries a one-paragraph narrative (PRD
Layer 2 §Financial model: "three scenarios only: base, upside, downside;
each scenario has one paragraph explaining the single assumption that drives it").

The audit bus mirrors the AGENTS_05/AGENTS_04 ``AuditBus`` protocol so the
models service publishes assumption events to the same Redis stream
(``fany:audit``) the rest of the platform subscribes to.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from fany_config.ids import ULID, new_id
from pydantic import BaseModel, Field


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ScenarioName(StrEnum):
    """The three PRD-mandated scenarios."""

    BASE = "base"
    UPSIDE = "upside"
    DOWNSIDE = "downside"


class Assumption(BaseModel):
    """One model assumption recorded for audit + defence.

    ``source`` cites where the value came from (Damodaran snapshot version, an
    adjusted-financials line item ULID, a rule output, or an analyst override).
    ``rationale`` is the human-readable reason. Both are mandatory so the
    audit trail can answer "why this number?" for every model input (EU AI Act
    explainability + PRD "no false precision: clearly label inputs derived vs
    reported").
    """

    ulid: ULID = Field(default_factory=new_id)
    key: str = Field(..., description="Stable assumption key, e.g. 'wacc.risk_free_rate'.")
    label: str
    value: float
    unit: str = Field(default="", description="e.g. '%', 'x', 'EUR'.")
    rationale: str
    source: str = Field(
        ..., description="Snapshot version, ULID, rule id, or 'analyst_override:<id>'."
    )
    derived: bool = Field(
        default=False,
        description="True when computed from inputs rather than reported/assumed.",
    )
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    scenario: ScenarioName = ScenarioName.BASE
    snapshot_version: str | None = Field(
        default=None, description="Damodaran snapshot version cited by this assumption."
    )


class Scenario(BaseModel):
    """One of base/upside/downside with its single driving assumption + narrative."""

    name: ScenarioName
    driving_assumption_key: str
    driving_assumption_value: float
    narrative: str = Field(
        ..., description="One paragraph explaining the single driving assumption."
    )
    outputs: dict[str, Any] = Field(default_factory=dict)


class AssumptionsLog(BaseModel):
    """Append-only log of every assumption feeding a model run."""

    run_id: str
    deal_id: str
    model: str = Field(..., description="'dcf' | 'lbo'.")
    snapshot_version: str | None = None
    assumptions: list[Assumption] = Field(default_factory=list)

    def add(
        self,
        key: str,
        label: str,
        value: float,
        *,
        rationale: str,
        source: str,
        unit: str = "",
        derived: bool = False,
        confidence: float = 0.8,
        scenario: ScenarioName = ScenarioName.BASE,
        snapshot_version: str | None = None,
    ) -> Assumption:
        a = Assumption(
            key=key,
            label=label,
            value=value,
            unit=unit,
            rationale=rationale,
            source=source,
            derived=derived,
            confidence=confidence,
            scenario=scenario,
            snapshot_version=snapshot_version or self.snapshot_version,
        )
        self.assumptions.append(a)
        return a

    def for_scenario(self, scenario: ScenarioName) -> list[Assumption]:
        """Return base assumptions overridden by scenario-specific ones."""
        base = {a.key: a for a in self.assumptions if a.scenario == ScenarioName.BASE}
        overrides = {a.key: a for a in self.assumptions if a.scenario == scenario}
        base.update(overrides)
        return list(base.values())


@runtime_checkable
class AuditBus(Protocol):
    def publish(self, event: dict[str, Any]) -> None: ...


class NullAuditBus:
    def publish(self, event: dict[str, Any]) -> None:
        return None


class CapturingAuditBus:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def publish(self, event: dict[str, Any]) -> None:
        self.events.append(dict(event))


def emit_assumptions(log: AssumptionsLog, bus: AuditBus) -> None:
    """Emit one audit event per assumption (AGENTS_08 consumes the stream)."""
    for a in log.assumptions:
        bus.publish(
            {
                "event": "model.assumption",
                "run_id": log.run_id,
                "deal_id": log.deal_id,
                "model": log.model,
                "ts": _now(),
                "key": a.key,
                "value": a.value,
                "unit": a.unit,
                "rationale": a.rationale,
                "source": a.source,
                "derived": a.derived,
                "confidence": a.confidence,
                "scenario": a.scenario.value,
                "snapshot_version": a.snapshot_version,
                "actor": "fany-models",
            }
        )


__all__ = [
    "Assumption",
    "AssumptionsLog",
    "AuditBus",
    "CapturingAuditBus",
    "NullAuditBus",
    "Scenario",
    "ScenarioName",
    "emit_assumptions",
]
