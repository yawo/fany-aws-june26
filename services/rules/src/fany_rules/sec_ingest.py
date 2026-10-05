"""arq task: ingest a batch of SEC comment letters as draft rule candidates (FULL_REVIEW_1 E2).

The PRD Layer 4 says "Parse 500 of these for a practitioner-grade rules
library." The parser (``fany_rules.sec_esma.parse_sec_letter``) was built but
nothing ingested even a sample: ``data/rules/sec/`` was empty and the arq
worker only ran a health-check cron. This module wires the parser to the arq
queue so a batch of EDGAR filing ids (or on-disk letter texts under
``data/rules/sec/``) becomes ``status=draft`` candidates with provenance,
without a network fetch in CI.

Hermetic by default: the task is best-effort + import-guarded so a missing
rules package or store in the arq container never crashes the worker. The
seed corpus under ``data/rules/sec/`` is public-domain SEC comment-letter
text so the ingestion is exercisable in CI without egress.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

log = logging.getLogger("fany_rules.sec_ingest")

#: Default on-disk corpus root. Each ``*.txt`` file is one SEC comment letter;
#: the filename (without extension) is the filing id. Public-domain text so
#: CI can ingest without a network fetch.
DEFAULT_CORPUS_ROOT = "data/rules/sec"


def ingest_sec_corpus(
    corpus_root: str = DEFAULT_CORPUS_ROOT, *, store: Any | None = None
) -> dict[str, Any]:
    """Ingest every ``*.txt`` letter under ``corpus_root`` as draft candidates.

    Returns a summary ``{letters, candidates, stored, errors}``. Idempotent:
    re-running on an already-ingested corpus upserts the same draft rules
    (the store's ``upsert_rule`` is keyed by ``(rule_id, version)``), so the
    arq cron can re-run safely.
    """
    from fany_rules.runner import RulesRunner
    from fany_rules.sec_esma import parse_sec_letter
    from fany_rules.store import build_store

    root = Path(corpus_root)
    summary: dict[str, Any] = {"letters": 0, "candidates": 0, "stored": 0, "errors": []}
    if not root.is_dir():
        summary["errors"].append(f"corpus root not found: {corpus_root}")
        return summary

    active_store = store if store is not None else build_store()
    owns_store = store is None
    runner = RulesRunner(store=active_store)
    letters = sorted(root.glob("*.txt"))
    summary["letters"] = len(letters)
    for letter in letters:
        filing_id = letter.stem
        try:
            text = letter.read_text(encoding="utf-8", errors="replace")
            candidates = parse_sec_letter(
                text,
                filing_id=filing_id,
                source_url=f"file://{letter}",
                accession_no=filing_id,
            )
            summary["candidates"] += len(candidates)
            for candidate in candidates:
                runner.store.upsert_rule(candidate.rule)
                summary["stored"] += 1
        except Exception as exc:  # pragma: no cover - defensive per-letter
            summary["errors"].append(f"{filing_id}: {exc}")
            log.warning("SEC ingest failed for %s: %s", filing_id, exc)
    if owns_store:
        active_store.close()
    return summary


async def ingest_sec_batch(
    ctx: dict[str, Any], *, corpus_root: str = DEFAULT_CORPUS_ROOT
) -> dict[str, Any]:
    """arq entrypoint: ingest the on-disk SEC corpus as draft candidates (E2).

    Best-effort + import-guarded so a missing rules package in the arq
    container never crashes the worker. Idempotent (re-running upserts the
    same drafts). The cron schedule is daily so the corpus stays current
    without an operator trigger.
    """
    try:
        return ingest_sec_corpus(corpus_root)
    except Exception as exc:  # pragma: no cover - a cron job must never crash arq
        log.warning("ingest_sec_batch failed: %s", exc)
        return {"letters": 0, "candidates": 0, "stored": 0, "errors": [str(exc)]}


__all__ = ["DEFAULT_CORPUS_ROOT", "ingest_sec_batch", "ingest_sec_corpus"]
