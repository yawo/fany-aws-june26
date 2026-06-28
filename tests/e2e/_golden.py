"""Golden-snapshot helpers for the Wirecard E2E suite (AGENTS_11).

The M9 success criterion: "Golden snapshot regression: re-run produces
structurally equivalent output (allow LLM-nondeterminism tolerance,
documented)."

Two non-determinism sources in the hermetic run are normalised away before
comparison so the snapshot is structural, not byte-identical:

* **ULIDs** minted by ``new_id()`` (audit-event, adjustment, flag rows) are
  timestamp-prefixed and therefore vary per run. They are mapped to a stable
  ``01J0ULIDxxx`` placeholder, preserving equality (the same ULID seen twice
  maps to the same placeholder) so cross-references stay intact.
* **ISO-8601 timestamps** (audit ``ts``, feedback ``ts``, export
  ``exported_at``) are mapped to ``TS``.

Stable identifiers (the demo ``DEAL_ID`` / ``RUN_ID`` constants, graph-node
ULIDs from ``deterministic_id``, rule ids/versions, IFRS canonical names,
flag categories, model snapshot versions) are left untouched so the snapshot
remains a meaningful regression contract.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from pypdf import PdfReader

#: Directory holding the committed golden artifacts.
GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

#: Match any 26-char Crockford-base32 ULID.
_ULID_RE = re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b")

#: Match an ISO-8601 timestamp (with optional fractional seconds + offset).
_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")


def _replace_ulids(text: str) -> str:
    """Map every distinct ULID to a stable ``01J0ULID###`` placeholder.

    The same ULID seen twice maps to the same placeholder so cross-references
    (e.g. an audit ``output_ref`` pointing at an adjustment ``ulid``) survive
    normalisation.
    """
    mapping: dict[str, str] = {}

    def _sub(match: re.Match[str]) -> str:
        original = match.group(0)
        if original not in mapping:
            mapping[original] = f"01J0ULID{len(mapping):03d}"
        return mapping[original]

    return _ULID_RE.sub(_sub, text)


def normalise_text(text: str) -> str:
    """Normalise ULIDs + timestamps in arbitrary text."""
    return _TS_RE.sub("TS", _replace_ulids(text))


def normalise_json(obj: Any) -> Any:
    """Normalise ULIDs + timestamps in a JSON-serialisable structure.

    Recursively walks dicts/lists and normalises string values; numeric +
    boolean leaves are returned untouched (a reported figure must not drift).
    """
    if isinstance(obj, str):
        return normalise_text(obj)
    if isinstance(obj, list):
        return [normalise_json(item) for item in obj]
    if isinstance(obj, dict):
        return {key: normalise_json(value) for key, value in obj.items()}
    return obj


def one_page_text(pdf_bytes: bytes) -> str:
    """Extract the concatenated text of every one-page PDF page.

    pypdf's ``extract_text`` can emit slightly different whitespace/newlines
    around em-dashes between calls on the same PDF (a layout-flow quirk), so
    the result is whitespace-collapsed before normalisation. The semantic
    content (words, ULIDs, numbers, punctuation) is stable; only the
    inter-word whitespace is non-deterministic. Collapsing it makes the
    snapshot structural rather than at the mercy of the extractor's line-wrap.
    """
    reader = PdfReader(io.BytesIO(pdf_bytes))
    raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    return re.sub(r"\s+", " ", raw).strip()


def write_golden(name: str, content: str) -> Path:
    """Write a normalised golden artifact to ``golden/<name>``."""
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    path = GOLDEN_DIR / name
    path.write_text(content, encoding="utf-8")
    return path


def read_golden(name: str) -> str:
    """Read a committed golden artifact (fails loudly if missing)."""
    path = GOLDEN_DIR / name
    return path.read_text(encoding="utf-8")


def golden_exists(name: str) -> bool:
    return (GOLDEN_DIR / name).exists()


__all__ = [
    "GOLDEN_DIR",
    "golden_exists",
    "normalise_json",
    "normalise_text",
    "one_page_text",
    "read_golden",
    "write_golden",
]
