"""Single source of truth for the current schema version.

Both ``types.py`` (NodeProps default) and ``migrations.py`` (latest_version)
import this so there is no risk of the two drifting. Bumped only on additive
migrations.
"""

from __future__ import annotations

#: Current deployed schema version. Matches the last entry in MIGRATIONS.
SCHEMA_VERSION: str = "1.2.0"
