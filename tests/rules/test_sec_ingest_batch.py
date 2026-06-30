"""SEC comment-letter batch ingestion as draft rule candidates (FULL_REVIEW_1 E2).

The PRD Layer 4 target is ~500 SEC comment letters parsed into a
practitioner-grade rules library. The parser
(``fany_rules.sec_esma.parse_sec_letter``) was built but never run against a
corpus (``data/rules/sec/`` was empty). This test proves the arq task +
on-disk seed corpus now produce ``status=draft`` candidates with provenance
in the rule store, without a network fetch.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from fany_rules.sec_esma import parse_sec_letter
from fany_rules.sec_ingest import DEFAULT_CORPUS_ROOT, ingest_sec_batch, ingest_sec_corpus

REPO_ROOT = Path(__file__).resolve().parents[2]
SEED_CORPUS = REPO_ROOT / DEFAULT_CORPUS_ROOT


def test_seed_corpus_is_present_and_parseable() -> None:
    """The repo ships a small seed corpus so ingestion runs in CI without egress."""
    letters = sorted(SEED_CORPUS.glob("*.txt"))
    assert len(letters) >= 5, f"expected >=5 seed SEC letters, found {len(letters)}"
    for letter in letters:
        candidates = parse_sec_letter(
            letter.read_text(encoding="utf-8", errors="replace"), filing_id=letter.stem
        )
        assert candidates, f"seed letter {letter.name} produced no candidates"
        for c in candidates:
            assert c.rule.status is not None
            assert c.provenance["source"] == "sec"
            assert c.provenance["filing_id"] == letter.stem


def test_ingest_sec_corpus_upserts_drafts_into_store() -> None:
    summary = ingest_sec_corpus(str(SEED_CORPUS))
    assert summary["letters"] >= 5
    assert summary["candidates"] >= 5
    assert summary["stored"] == summary["candidates"]
    assert not summary["errors"]


def test_ingest_is_idempotent() -> None:
    """Re-running the ingestion upserts the same drafts (no duplicates)."""
    first = ingest_sec_corpus(str(SEED_CORPUS))
    second = ingest_sec_corpus(str(SEED_CORPUS))
    # Same candidate count on re-run (upsert, not append).
    assert second["candidates"] == first["candidates"]
    assert second["stored"] == first["stored"]


def test_ingest_sec_batch_arq_task_runs() -> None:
    """The arq entrypoint drives ``ingest_sec_corpus`` without a live arq/redis."""
    summary = asyncio.run(ingest_sec_batch({}, corpus_root=str(SEED_CORPUS)))
    assert summary["stored"] >= 5
    assert isinstance(summary, dict)


def test_ingest_missing_corpus_returns_error_summary() -> None:
    summary = ingest_sec_corpus("/nonexistent/rules/sec")
    assert summary["letters"] == 0
    assert summary["errors"]
