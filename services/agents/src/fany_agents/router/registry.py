"""Specialist registry used by the router dispatch node (AGENTS_05).

A simple in-process registry mapping specialist name -> :class:`SpecialistAgent`.
Specialist implementations live in AGENTS_06 (``services/agents/specialists``);
this registry only owns the lookup so the router can dispatch without
importing specialist modules directly.
"""

from __future__ import annotations

from fany_agents.protocol import SpecialistAgent


class InMemorySpecialistRegistry:
    """In-process registry of specialists (AGENTS_06 registers here)."""

    def __init__(self) -> None:
        self._agents: dict[str, SpecialistAgent] = {}

    def register(self, agent: SpecialistAgent) -> None:
        name = getattr(agent, "name", "")
        if not name:
            raise ValueError("SpecialistAgent requires a non-empty .name")
        self._agents[name] = agent

    def get(self, name: str) -> SpecialistAgent | None:
        return self._agents.get(name)

    def all(self) -> list[SpecialistAgent]:
        return list(self._agents.values())

    def names(self) -> list[str]:
        return sorted(self._agents)


__all__ = ["InMemorySpecialistRegistry"]
