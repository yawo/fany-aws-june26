"""Data-room auto-sync poller (Year 2).

# ponytail: stub for Year 2
Provides a polling mechanism to detect new documents in a connected data room
and trigger the ingestion pipeline. Follows the provider pattern established
by :mod:`fany_integrations.providers.base`.
"""

from __future__ import annotations

import logging

log = logging.getLogger("fany_integrations.providers.auto_sync")


class DataroomPoller:
    """Polls a data room for new documents at a configurable interval.

    # ponytail: stub for Year 2
    The poller will integrate with the existing DataRoomProvider interface
    to list documents and diff against the last-seen set.
    """

    def __init__(self, dataroom_id: str) -> None:
        self.dataroom_id = dataroom_id

    async def poll(self, dataroom_id: str) -> list[str]:
        """Poll for new document IDs since the last sync.

        # ponytail: stub for Year 2
        Returns an empty list until the diff engine is implemented.
        """
        log.info("auto_sync poll stub called for dataroom %s", dataroom_id)
        return []


async def start_polling(dataroom_id: str, interval_seconds: int = 300) -> None:
    """Start background polling for a data room.

    # ponytail: stub for Year 2
    Will schedule recurring poll calls at ``interval_seconds``. Currently a
    no-op placeholder for the async scheduler integration.
    """
    log.info(
        "auto_sync start_polling stub: dataroom=%s interval=%ds",
        dataroom_id,
        interval_seconds,
    )


__all__ = ["DataroomPoller", "start_polling"]
