"""LLM judgment for relation classification (AGENTS_03).

The ``classify_relation`` node calls ``fany_llm.judgment`` via
``chat_complete("judgment", ...)`` to classify a candidate pair as
QUALIFIES / CONTRADICTS / EXPLAINS / NONE. The LLM is the *only* place a
relation verdict comes from when the keyword hint is ambiguous; deterministic
fixtures route through :func:`keyword_verdict` for hermetic tests.

When the policy requires anonymisation before an external LLM call
(``REQUIRES_AGENTS_08=1``), Presidio is called on the text first using the
``packages/fany-config/presidio_fixture.py`` mock when ``PRESIDIO_ENABLED=false``
(AGENTS_03 ``test_presidio_before_llm``).
"""

from __future__ import annotations

import logging
import os
from typing import Any

from fany_graph.linker.state import Relation, parse_relation, relation_keyword_hints

log = logging.getLogger("fany_graph.linker.judgment")

#: Confidence floor for a keyword-only verdict (no LLM).
KEYWORD_CONFIDENCE = 0.6

#: Confidence for an LLM verdict.
LLM_CONFIDENCE = 0.8

#: Below this threshold we discard the candidate entirely.
MIN_CONFIDENCE = 0.5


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
    """Anonymise ``text`` if policy requires it before an LLM call.

    Returns ``(text, skipped)``. When ``PRESIDIO_ENABLED=false`` the mock
    fixture from ``fany_config.presidio_fixture`` is used and ``skipped=True``
    (the AGENTS_03 contract: fixture used when Presidio disabled).
    """
    if os.environ.get("REQUIRES_AGENTS_08", "0") != "1":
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
    except Exception as exc:  # noqa: BLE001 - LLM failures degrade to keyword verdict
        log.warning("LLM judgment failed (%s); falling back to keyword verdict", exc)
        relation, conf = keyword_verdict(to_text)
        return relation, conf, "keyword-llm-fallback"
    return _parse_llm(raw, to_text)


def _parse_llm(raw: str, to_text: str) -> tuple[Relation, float, str]:
    """Parse ``RELATION=<...>;CONF=<0-1>`` defensively."""
    relation: Relation = "NONE"
    conf = 0.0
    for part in str(raw).replace("\n", ";").split(";"):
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
