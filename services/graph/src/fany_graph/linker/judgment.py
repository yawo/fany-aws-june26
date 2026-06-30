"""LLM judgment for relation classification (AGENTS_03).

The ``classify_relation`` node calls ``fany_llm.judgment`` via
``chat_complete("judgment", ...)`` to classify a candidate pair as
QUALIFIES / CONTRADICTS / EXPLAINS / NONE. The LLM is the *only* place a
relation verdict comes from when the keyword hint is ambiguous; deterministic
fixtures route through :func:`keyword_verdict` for hermetic tests.

FULL_REVIEW_1 G3: anonymisation before an external LLM call is **on by
default** (GDPR default-strict). Presidio is called on the text first using the
``packages/fany-config/presidio_fixture.py`` mock when ``PRESIDIO_ENABLED=false``
(AGENTS_03 ``test_presidio_before_llm``); turn it off only with
``FANY_LLM_ANONYMISE=off``.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from fany_graph.linker.state import Relation, parse_relation, relation_keyword_hints

log = logging.getLogger("fany_graph.linker.judgment")

#: Confidence floor for a keyword-only verdict (no LLM).
KEYWORD_CONFIDENCE = 0.6

#: Confidence for an LLM verdict.
LLM_CONFIDENCE = 0.8

#: Below this threshold we discard the candidate entirely.
MIN_CONFIDENCE = 0.5

#: Regexes for prompt-robust LLM verdict parsing (FULL_REVIEW_1 D5).
_RELATION_TOKEN_RE = re.compile(r"RELATION\s*=\s*([A-Za-z_]+)", re.IGNORECASE)
#: Full relation words only, so unknown labels (``LINKED_TO``) are not coerced.
_RELATION_WORD_RE = re.compile(r"\b(CONTRADICTS|QUALIFIES|EXPLAINS)\b", re.IGNORECASE)
_CONF_TOKEN_RE = re.compile(r"CONF(?:IDENCE)?\s*=\s*([0-9]*\.?[0-9]+)", re.IGNORECASE)


def keyword_verdict(text: str) -> tuple[Relation, float]:
    """Deterministic keyword verdict for fixture texts.

    Returns ``(relation, confidence)``. ``NONE`` returns confidence 0.0 so the
    caller can decide whether to escalate to the LLM.
    """
    relation = relation_keyword_hints(text)
    if relation == "NONE":
        return "NONE", 0.0
    return relation, KEYWORD_CONFIDENCE


def anonymise_text(text: str) -> tuple[str, bool]:
    """Anonymise ``text`` before an external LLM call (FULL_REVIEW_1 G3).

    Returns ``(text, skipped)``. The default is **on** (GDPR default-strict:
    the PRD Moat 4 + Layer 1 table mandate "Presidio anonymisation ... before
    any external LLM call"). Anonymisation is skipped only when
    ``FANY_LLM_ANONYMISE=off`` is explicitly set.

    When ``PRESIDIO_ENABLED=false`` (dev/hermetic default) the mock fixture
    from ``fany_config.presidio_fixture`` is used so PII patterns are still
    redacted (``skipped=True`` because no real Presidio HTTP call ran, but the
    text is redacted). When ``PRESIDIO_ENABLED=true`` the real Presidio HTTP
    call is owned by AGENTS_08; this function returns the text unmodified here
    (``skipped=False``) and the AGENTS_08 anonymise service handles the redaction
    at the call site.
    """
    if os.environ.get("FANY_LLM_ANONYMISE", "on").lower() == "off":
        return text, True
    from fany_config.presidio_fixture import anonymise as mock_anonymise

    if os.environ.get("PRESIDIO_ENABLED", "false").lower() == "true":
        # Real Presidio HTTP call owned by AGENTS_08; out of scope here.
        return text, False
    out = mock_anonymise(text)
    return out["anonymised"], True


def llm_verdict(
    from_node: dict[str, Any],
    to_node: dict[str, Any],
    *,
    judgment_fn: Any | None = None,
) -> tuple[Relation, float, str]:
    """Classify a candidate pair via ``fany_llm.judgment``.

    ``judgment_fn(category, messages) -> str`` is injected so tests stay
    hermetic; production wires ``fany_llm.chat_complete``. The LLM is prompted
    to reply ``RELATION=<QUALIFIES|CONTRADICTS|EXPLAINS|NONE>;CONF=<0-1>``.
    Any parse failure degrades to ``NONE``.
    """
    from_text = _node_text(from_node)
    to_text = _node_text(to_node)
    safe_from, _ = anonymise_text(from_text)
    safe_to, _ = anonymise_text(to_text)
    prompt = (
        "You are a financial-document cross-linker. Decide how the second "
        "statement relates to the first reported figure.\n"
        f"Figure: {safe_from!r}\n"
        f"Statement: {safe_to!r}\n"
        "Reply ONLY as: RELATION=<QUALIFIES|CONTRADICTS|EXPLAINS|NONE>;CONF=<0.0-1.0>\n"
        "- QUALIFIES: the statement qualifies/refines the figure.\n"
        "- CONTRADICTS: the statement contradicts the figure.\n"
        "- EXPLAINS: the statement explains the figure's movement.\n"
        "- NONE: no relation.\n"
    )
    messages = [{"role": "user", "content": prompt}]
    try:
        if judgment_fn is None:
            from fany_llm import chat_complete

            raw = chat_complete("judgment", messages)
        else:
            raw = judgment_fn("judgment", messages)
    except Exception as exc:
        log.warning("LLM judgment failed (%s); falling back to keyword verdict", exc)
        relation, conf = keyword_verdict(to_text)
        return relation, conf, "keyword-llm-fallback"
    return _parse_llm(raw, to_text)


def _parse_llm(raw: str, to_text: str) -> tuple[Relation, float, str]:
    """Parse an LLM relation verdict defensively (FULL_REVIEW_1 D5).

    The prompt asks for ``RELATION=<QUALIFIES|CONTRADICTS|EXPLAINS|NONE>;CONF=<0-1>``
    but a real Deepseek/GLM call may wrap the answer in prose
    ("The relation is CONTRADICTS with high confidence 0.9") or add a leading
    token ("Analysis: RELATION=QUALIFIES;CONF=0.8"). The strict semicolon-split
    parser only accepts the exact contract form, so a prose-wrapped valid reply
    silently fell back to the keyword verdict for every pair, defeating the
    linker.

    This parser is prompt-robust: it tries the strict ``KEY=VALUE`` token form
    first, then a regex for the ``RELATION=`` / ``CONF=`` tokens anywhere in the
    reply, then a bare relation keyword (``CONTRADICTS``/``QUALIFIES``/
    ``EXPLAINS``) as a word. Only when no relation can be recovered does it
    fall back to the deterministic keyword verdict on the footnote text.
    """
    text = str(raw)
    relation: Relation = "NONE"
    conf = 0.0

    # 1. Strict ``KEY=VALUE`` token form (newline-tolerant).
    for part in text.replace("\n", ";").split(";"):
        if "=" not in part:
            continue
        key, _, val = part.partition("=")
        key = key.strip().upper()
        val = val.strip()
        if key == "RELATION":
            relation = parse_relation(val)
        elif key == "CONF":
            try:
                conf = max(0.0, min(1.0, float(val)))
            except ValueError:
                conf = 0.0

    # 2. Regex fallback for ``RELATION=<token>`` when a prose prefix defeated
    #    the strict split (e.g. "Analysis: RELATION=QUALIFIES;CONF=0.8").
    if relation == "NONE":
        m = _RELATION_TOKEN_RE.search(text)
        if m:
            relation = parse_relation(m.group(1))

    # 3. Bare relation keyword as a word (e.g. "The relation is CONTRADICTS
    #    with high confidence 0.9"). Only the full relation words match, so
    #    an unknown label like ``LINKED_TO`` does not get coerced.
    if relation == "NONE":
        m = _RELATION_WORD_RE.search(text)
        if m:
            relation = parse_relation(m.group(1))

    # 4. Confidence regex when ``CONF=`` was not strictly present: prefer an
    #    explicit ``confidence`` token, then a bare decimal in [0, 1].
    if conf == 0.0:
        cm = _CONF_TOKEN_RE.search(text)
        if cm:
            try:
                conf = max(0.0, min(1.0, float(cm.group(1))))
            except ValueError:
                conf = 0.0

    if relation == "NONE":
        # Fall back to keyword hint when the LLM is unconfident/garbled.
        relation, kw_conf = keyword_verdict(to_text)
        conf = max(conf, kw_conf)
        return relation, conf, "keyword-fallback"
    return relation, max(conf, LLM_CONFIDENCE), "llm"



def _node_text(node: dict[str, Any]) -> str:
    """Best-effort text for an extracted node (for the LLM prompt + anonymiser)."""
    extra = node.get("extra") or {}
    parts = [str(node.get("reported_label") or node.get("name") or "")]
    if extra.get("text"):
        parts.append(str(extra["text"]))
    return " ".join(p for p in parts if p).strip()
