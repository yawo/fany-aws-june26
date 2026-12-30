"""Decision (system-one) client — ``FANY_DECISION_*`` slot.

Targets a Microsoft Decision / JEV-compatible "system one" endpoint:
Azure AI Foundry route ``{origin}/providers/microsoft/v1/systemone``
(model e.g. ``Decision-1.1``), or any host exposing ``{base}/systemone``.
Configured via the decision capability slot (canonical
``FANY_DECISION_BASE_URL/_MODEL/_API_KEY``; deprecated
``AZURE_OPENAI_DECISION_ENDPOINT/_MODEL/_API_KEY`` alias still works).

Honest status: there is **no call site** for decision/JEV in the
platform yet, and the wire shape below follows the documented systemone contract — the
probe keys available during development were masked/truncated and
every endpoint returned Azure ``401 invalid subscription key``, so no
real request/response pair has been observed. The client is therefore
defensive: it sends the documented-by-convention body
``{model, state, questions[]}`` and parses several plausible answer
shapes (``answers`` / ``results`` / ``decisions`` / ``output`` as a
list of ``{id, value|choice|answer, confidence, probabilities}`` or a
dict keyed by question id). Verify against the live endpoint before
wiring a product call site; adjust the parser, not the callers.

Unconfigured slot -> :class:`DecisionNotConfiguredError` (fail-closed,
naming the vars to set). HTTP/transport/malformed -> :class:`DecisionError`.
The API key and state content are never logged.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from fany_config import ProviderSlot, slot_from_env

log = logging.getLogger("fany_llm.decision")


class DecisionError(RuntimeError):
    """Decision call failed (status/transport/shape, never content)."""


class DecisionNotConfiguredError(DecisionError):
    """No decision slot configured (or partially — message names vars)."""


@dataclass(frozen=True)
class DecisionQuestion:
    """One question put to the decision model.

    ``kind`` is the JEV-style question type (``choice``, ``score``,
    ``noul``/yes-no, ...); ``choices`` lists the options for choice
    questions. Unknown kinds pass through to the provider.
    """

    id: str
    question: str
    kind: str = "choice"
    choices: tuple[str, ...] = ()

    def to_wire(self) -> dict[str, Any]:
        # Documented systemone shape (Microsoft Learn, Decision-1.1):
        # questions is a MAP id -> {type, instructions, criteria};
        # choice criteria is a dict option->description, score criteria
        # an ordered list, noul criteria optional {true,false}. The
        # previous list-of-{id,question,choices} shape got HTTP 422 live.
        payload: dict[str, Any] = {
            "type": self.kind,
            "instructions": self.question,
        }
        if self.choices:
            if self.kind == "score":
                payload["criteria"] = list(self.choices)
            else:
                payload["criteria"] = {choice: choice for choice in self.choices}
        return payload


@dataclass(frozen=True)
class DecisionAnswer:
    """One parsed answer; ``raw`` keeps the provider item for audit."""

    id: str
    value: Any = None
    confidence: float | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DecisionResult:
    model: str
    answers: tuple[DecisionAnswer, ...]
    raw: Mapping[str, Any] = field(default_factory=dict)

    def by_id(self, question_id: str) -> DecisionAnswer | None:
        for answer in self.answers:
            if answer.id == question_id:
                return answer
        return None


def _resolve_slot(slot: ProviderSlot | None) -> ProviderSlot:
    if slot is not None:
        return slot
    try:
        resolved = slot_from_env("decision")
    except ValueError as exc:  # partial triple, names missing vars
        raise DecisionNotConfiguredError(str(exc)) from exc
    if resolved is None:
        raise DecisionNotConfiguredError(
            "decision slot not configured; set " "FANY_DECISION_BASE_URL/_MODEL/_API_KEY"
        )
    return resolved


def _parse_answer(question_id: str, item: Any) -> DecisionAnswer:
    if not isinstance(item, Mapping):
        return DecisionAnswer(id=question_id, value=item)
    value: Any = None
    for key in ("value", "choice", "answer", "decision", "label", "noul", "score"):
        if item.get(key) is not None:
            value = item[key]
            break
    confidence: float | None = None
    for key in ("confidence", "probability", "score"):
        raw_conf = item.get(key)
        if isinstance(raw_conf, int | float) and not isinstance(raw_conf, bool):
            confidence = float(raw_conf)
            break
    probabilities: dict[str, float] = {}
    raw_probs = item.get("probabilities") or item.get("probs") or item.get("distribution")
    if isinstance(raw_probs, Mapping):
        for name, prob in raw_probs.items():
            if isinstance(prob, int | float) and not isinstance(prob, bool):
                probabilities[str(name)] = float(prob)
    if value is None and probabilities:
        value = max(probabilities, key=lambda name: probabilities[name])
    if confidence is None and probabilities and isinstance(value, str):
        confidence = probabilities.get(value)
    return DecisionAnswer(
        id=str(item.get("id") or item.get("question_id") or question_id),
        value=value,
        confidence=confidence,
        probabilities=probabilities,
        raw=dict(item),
    )


def parse_decision_response(
    data: Any, *, model: str, questions: Sequence[DecisionQuestion]
) -> DecisionResult:
    """Parse a system-one response defensively (shape unverified live)."""
    if not isinstance(data, Mapping):
        raise DecisionError("malformed decision response: not an object")
    container: Any = None
    for key in ("answers", "results", "decisions", "output", "data"):
        if data.get(key) is not None:
            container = data[key]
            break
    if container is None and questions and any(q.id in data for q in questions):
        container = data  # answers keyed directly by question id
    if container is None:
        raise DecisionError("malformed decision response: no answers/results field")
    answers: list[DecisionAnswer] = []
    if isinstance(container, Mapping):
        for qid, item in container.items():
            answers.append(_parse_answer(str(qid), item))
    elif isinstance(container, list):
        for idx, item in enumerate(container):
            fallback_id = questions[idx].id if idx < len(questions) else str(idx)
            answers.append(_parse_answer(fallback_id, item))
    else:
        raise DecisionError("malformed decision response: answers is not a list/object")
    if not answers:
        raise DecisionError("empty decision response")
    return DecisionResult(
        model=str(data.get("model") or model), answers=tuple(answers), raw=dict(data)
    )


def decide(
    state: Any,
    questions: Sequence[DecisionQuestion],
    *,
    slot: ProviderSlot | None = None,
    transport: Any = None,
    timeout: float = 30.0,
) -> DecisionResult:
    """Ask the decision model ``questions`` about ``state``.

    ``state`` is passed through as JSON (string or object). No retry:
    callers decide whether a decision is worth re-asking.
    """
    import httpx

    resolved = _resolve_slot(slot)
    payload = {
        "model": resolved.model,
        "state": state,
        "questions": {q.id: q.to_wire() for q in questions},
    }
    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            response = client.post(resolved.endpoint(), json=payload, headers=resolved.headers())
    except httpx.HTTPError as exc:
        raise DecisionError(f"transport error: {type(exc).__name__}") from exc
    if response.status_code != 200:
        # Include a body excerpt: a bare "HTTP 422" hid the schema
        # error during the live probe. Provider error bodies name the
        # offending field; they do not echo the API key.
        excerpt = response.text.strip().replace("\n", " ")[:500]
        raise DecisionError(f"HTTP {response.status_code}: {excerpt}")
    try:
        data = response.json()
    except Exception as exc:
        raise DecisionError("malformed decision response: not JSON") from exc
    result = parse_decision_response(data, model=resolved.model, questions=questions)
    log.info("decision ok: model=%s answers=%d", result.model, len(result.answers))
    return result


__all__ = [
    "DecisionAnswer",
    "DecisionError",
    "DecisionNotConfiguredError",
    "DecisionQuestion",
    "DecisionResult",
    "decide",
    "parse_decision_response",
]
