"""LLM judgment prompt-robustness + REQUIRES_LLM live contract (FULL_REVIEW_1 D5).

The hermetic e2e suite injects a deterministic ``judgment_fn`` stub that always
replies ``RELATION=<...>;CONF=<0-1>``. A real Deepseek/GLM call may wrap the
verdict in prose ("The relation is CONTRADICTS with high confidence 0.9"),
which would silently fall back to the keyword verdict for every pair and
defeat the linker.

This module proves:
  1. The parser accepts paraphrased *valid* replies (5 variants) and classifies
     the right relation.
  2. The parser degrades cleanly (NONE + keyword fallback) on malformed replies
     (3 variants) rather than raising.
  3. ``REQUIRES_LLM=1`` exercises the real ``fany_llm.chat_complete("judgment")``
     path against the configured endpoint; skipped without infra (no live LLM
     key), so the hermetic gate is unaffected.
"""

from __future__ import annotations

import os

import pytest
from fany_graph.linker.judgment import llm_verdict
from fany_graph.linker.state import Relation

_LINE_ITEM = {
    "label": "LineItem",
    "name": "Revenue",
    "reported_label": "Revenue",
    "canonical_ifrs": "Revenue",
}
_FOOTNOTE = {
    "label": "Footnote",
    "name": "Revenue note",
    "extra": {"text": "Revenue contradicts the prior period due to restatement."},
}


# ---------------------------------------------------------------------------
# 1. Paraphrased valid replies: parser accepts + classifies the right relation.
# ---------------------------------------------------------------------------

_VALID_PARAPHRASES: list[tuple[str, Relation]] = [
    # The contract form (hermetic stub shape).
    ("RELATION=CONTRADICTS;CONF=0.85", "CONTRADICTS"),
    # Newlines instead of the contract's semicolons.
    ("RELATION=CONTRADICTS\nCONF=0.9", "CONTRADICTS"),
    # Lower-case + whitespace.
    ("relation = contradicts ; conf = 0.7", "CONTRADICTS"),
    # Prose-prefixed verdict (a real LLM wrapping the answer).
    ("The relation is CONTRADICTS;CONF=0.9.", "CONTRADICTS"),
    # Prose-wrapped verdict with extra tokens.
    ("Analysis: RELATION=QUALIFIES;CONF=0.8 because footnote refines the figure", "QUALIFIES"),
]


@pytest.mark.parametrize("reply,expected", _VALID_PARAPHRASES)
def test_parser_accepts_paraphrased_valid_replies(
    reply: str, expected: Relation, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Anonymisation must be on by default (G3); keep the hermetic mock fixture.
    monkeypatch.delenv("FANY_LLM_ANONYMISE", raising=False)
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")

    def fake_judgment(category: str, messages: list[dict[str, str]]) -> str:
        assert category == "judgment"
        return reply

    relation, conf, via = llm_verdict(_LINE_ITEM, _FOOTNOTE, judgment_fn=fake_judgment)
    assert relation == expected, f"reply {reply!r} parsed as {relation}, expected {expected}"
    # A valid relation from the LLM floors confidence at LLM_CONFIDENCE (0.8).
    assert conf >= 0.8
    assert via == "llm"


# ---------------------------------------------------------------------------
# 2. Malformed replies: parser degrades cleanly, never raises.
# ---------------------------------------------------------------------------

_MALFORMED_REPLIES: list[str] = [
    # Empty/garbled: no token, no relation word -> keyword fallback.
    "",
    # Right shape but unknown relation label (``LINKED_TO`` is not a Relation).
    "RELATION=LINKED_TO;CONF=0.5",
    # Pure prose with no relation token and no relation word.
    "The footnote is unclear; please rephrase the question.",
]


@pytest.mark.parametrize("reply", _MALFORMED_REPLIES)
def test_parser_degrades_cleanly_on_malformed_replies(
    reply: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FANY_LLM_ANONYMISE", raising=False)
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")

    def fake_judgment(category: str, messages: list[dict[str, str]]) -> str:
        return reply

    relation, conf, via = llm_verdict(_LINE_ITEM, _FOOTNOTE, judgment_fn=fake_judgment)
    # Malformed replies never raise; they fall back to the keyword verdict on
    # the footnote text. The footnote contains "contradicts" so the keyword
    # fallback should classify CONTRADICTS (NONE only if no keyword matches).
    assert via == "keyword-fallback"
    # Confidence is bounded by the keyword floor (0.0..0.6); never a spurious
    # LLM_CONFIDENCE on a malformed reply.
    assert conf <= 0.6


def test_llm_exception_falls_back_to_keyword(monkeypatch: pytest.MonkeyPatch) -> None:
    # A live LLM that raises (network, 5xx after retries) must not crash the
    # linker; llm_verdict degrades to the keyword verdict (D4 + D5).
    monkeypatch.delenv("FANY_LLM_ANONYMISE", raising=False)
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")

    def raising_judgment(category: str, messages: list[dict[str, str]]) -> str:
        raise RuntimeError("simulated LLM outage")

    relation, conf, via = llm_verdict(_LINE_ITEM, _FOOTNOTE, judgment_fn=raising_judgment)
    assert via == "keyword-llm-fallback"
    assert relation in ("CONTRADICTS", "NONE")


# ---------------------------------------------------------------------------
# 3. REQUIRES_LLM=1: exercise the real fany_llm.chat_complete("judgment") path.
# ---------------------------------------------------------------------------

_LLM_GATE = pytest.mark.skipif(
    os.environ.get("REQUIRES_LLM", "0") != "1",
    reason="live LLM judgment contract; set REQUIRES_LLM=1 + a real LLM_*_JUDGMENT_* env",
)


@_LLM_GATE
def test_live_llm_judgment_reply_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    # When a real LLM endpoint is configured, llm_verdict with no injection
    # routes through fany_llm.chat_complete("judgment"). The reply must parse
    # (or degrade to the keyword fallback) without raising.
    monkeypatch.delenv("FANY_LLM_ANONYMISE", raising=False)
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")

    # No judgment_fn injection -> production path (fany_llm.chat_complete).
    relation, conf, via = llm_verdict(_LINE_ITEM, _FOOTNOTE)
    assert relation in ("QUALIFIES", "CONTRADICTS", "EXPLAINS", "NONE")
    assert 0.0 <= conf <= 1.0
    assert via in ("llm", "keyword-fallback", "keyword-llm-fallback")
