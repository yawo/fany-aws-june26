"""The canonical IFRS vocabulary the normaliser can emit (REVIEW_OPUS_OCT C4).

A rule or specialist that matches a canonical name outside this set can never
fire, so the rule-pack loader validates against it. The vocabulary is the
taxonomy (``canonical_taxonomy.json``) plus every canonical a deterministic
mapping (``mappings.json``) resolves to.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path


def ifrs_data_root() -> Path:
    """``FANY_IFRS_DATA_ROOT`` if set, else the repo's ``data/ifrs``."""
    env = os.environ.get("FANY_IFRS_DATA_ROOT", "")
    # this file: <repo>/packages/fany-config/src/fany_config/ifrs_vocabulary.py
    return Path(env) if env else Path(__file__).resolve().parents[4] / "data" / "ifrs"


@lru_cache(maxsize=4)
def emittable_canonicals(data_root: Path | None = None) -> frozenset[str]:
    """Every canonical name the IFRS normaliser can produce."""
    root = data_root or ifrs_data_root()
    names: set[str] = set()
    taxonomy = root / "canonical_taxonomy.json"
    if taxonomy.exists():
        for group in json.loads(taxonomy.read_text(encoding="utf-8"))["categories"].values():
            names.update(group)
    mappings = root / "mappings.json"
    if mappings.exists():
        data = json.loads(mappings.read_text(encoding="utf-8"))
        names.update(m["canonical_ifrs"] for m in data.get("mappings", []))
    return frozenset(names)


__all__ = ["emittable_canonicals", "ifrs_data_root"]
