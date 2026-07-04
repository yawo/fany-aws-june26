"""Flag lifecycle store (AGENTS_22).

Holds the mutable lifecycle overlay (:class:`FlagState`) keyed by ``flag_id``.
Flags default to ``open`` on first touch; the store folds status changes and
supports the partner's Monday-morning query (``?status=open&assignee=me``).

Hermetic default is in-memory; the Postgres backing is the documented upgrade
path — the interface below is what the API depends on.

# ponytail: in-memory dict; swap for a Postgres table when lifecycle state
# must survive a restart (same pattern as the audit store).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from fany_config import FlagState, FlagStatus


def _now() -> str:
    return datetime.now(UTC).isoformat()


class FlagLifecycleStore(Protocol):
    """Read/write contract the API depends on."""

    def get(self, deal_id: str, flag_id: str) -> FlagState: ...

    def set_status(
        self,
        deal_id: str,
        flag_id: str,
        *,
        status: FlagStatus,
        assignee: str | None = None,
        resolution_note: str | None = None,
    ) -> FlagState: ...

    def list(
        self,
        deal_id: str,
        *,
        status: FlagStatus | None = None,
        assignee: str | None = None,
    ) -> list[FlagState]: ...


class InMemoryFlagLifecycleStore:
    """Hermetic in-memory implementation of :class:`FlagLifecycleStore`."""

    def __init__(self) -> None:
        self._states: dict[tuple[str, str], FlagState] = {}

    def get(self, deal_id: str, flag_id: str) -> FlagState:
        state = self._states.get((deal_id, flag_id))
        if state is None:
            state = FlagState(flag_id=flag_id, deal_id=deal_id, updated_at=_now())
            self._states[(deal_id, flag_id)] = state
        return state

    def set_status(
        self,
        deal_id: str,
        flag_id: str,
        *,
        status: FlagStatus,
        assignee: str | None = None,
        resolution_note: str | None = None,
    ) -> FlagState:
        current = self.get(deal_id, flag_id)
        state = FlagState(
            flag_id=flag_id,
            deal_id=deal_id,
            status=status,
            # Sticky fields: keep the prior value unless the caller overrides it.
            assignee=assignee if assignee is not None else current.assignee,
            resolution_note=(
                resolution_note if resolution_note is not None else current.resolution_note
            ),
            resolved_at=_now() if status.is_resolved else None,
            updated_at=_now(),
        )
        self._states[(deal_id, flag_id)] = state
        return state

    def list(
        self,
        deal_id: str,
        *,
        status: FlagStatus | None = None,
        assignee: str | None = None,
    ) -> list[FlagState]:
        out = [s for s in self._states.values() if s.deal_id == deal_id]
        if status is not None:
            out = [s for s in out if s.status == status]
        if assignee is not None:
            out = [s for s in out if s.assignee == assignee]
        return sorted(out, key=lambda s: s.flag_id)


__all__ = ["FlagLifecycleStore", "InMemoryFlagLifecycleStore"]
