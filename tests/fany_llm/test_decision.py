"""Decision (system-one) client: hermetic, mocked transport.

Wire shape unverified live (probe keys masked, Azure 401); tests pin
the defensive parser's accepted shapes, not a live contract.
"""

from __future__ import annotations

import json
import os

import httpx
import pytest
from fany_llm.decision import (
    DecisionError,
    DecisionNotConfiguredError,
    DecisionQuestion,
    decide,
    parse_decision_response,
)

AZURE_ROOT = "https://hotepconseil.services.ai.azure.com"
QUESTIONS = [
    DecisionQuestion(id="go", question="Proceed?", kind="choice", choices=("yes", "no")),
    DecisionQuestion(id="risk", question="Risk level?", kind="score"),
]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(("FANY_DECISION_", "AZURE_OPENAI_")):
            monkeypatch.delenv(name, raising=False)


def _set_slot(monkeypatch):
    monkeypatch.setenv("FANY_DECISION_BASE_URL", AZURE_ROOT)
    monkeypatch.setenv("FANY_DECISION_MODEL", "Decision-1.1")
    monkeypatch.setenv("FANY_DECISION_API_KEY", "test-key-not-real")


def test_decide_wire_and_parse(monkeypatch):
    _set_slot(monkeypatch)
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["api_key"] = request.headers.get("api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "model": "Decision-1.1",
            "answers": [
                {"id": "go", "choice": "yes", "probabilities": {"yes": 0.8, "no": 0.2}},
                {"id": "risk", "value": 3, "confidence": 0.6},
            ],
        })

    result = decide({"deal": "x"}, QUESTIONS, transport=httpx.MockTransport(handler))
    assert seen["url"] == f"{AZURE_ROOT}/providers/microsoft/v1/systemone"
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["api_key"] == "test-key-not-real"
    assert seen["body"]["model"] == "Decision-1.1"
    assert seen["body"]["state"] == {"deal": "x"}
    assert seen["body"]["questions"][0]["choices"] == ["yes", "no"]
    go = result.by_id("go")
    assert go is not None and go.value == "yes" and go.confidence == 0.8
    risk = result.by_id("risk")
    assert risk is not None and risk.value == 3


def test_parse_keyed_and_results_shapes():
    keyed = parse_decision_response(
        {"answers": {"go": {"answer": "no", "confidence": 0.9}}},
        model="m", questions=QUESTIONS,
    )
    assert keyed.by_id("go").value == "no"  # type: ignore[union-attr]
    listed = parse_decision_response(
        {"results": [{"value": "yes"}]}, model="m", questions=QUESTIONS
    )
    assert listed.answers[0].id == "go"  # positional fallback to question id
    probs_only = parse_decision_response(
        {"answers": [{"id": "go", "probabilities": {"yes": 0.3, "no": 0.7}}]},
        model="m", questions=QUESTIONS,
    )
    assert probs_only.by_id("go").value == "no"  # type: ignore[union-attr]


def test_unconfigured_and_partial_fail_closed(monkeypatch):
    with pytest.raises(DecisionNotConfiguredError, match="FANY_DECISION_BASE_URL"):
        decide("state", QUESTIONS)
    monkeypatch.setenv("FANY_DECISION_BASE_URL", AZURE_ROOT)
    with pytest.raises(DecisionNotConfiguredError, match="FANY_DECISION_MODEL"):
        decide("state", QUESTIONS)


def test_http_and_malformed_raise(monkeypatch):
    _set_slot(monkeypatch)
    with pytest.raises(DecisionError, match="HTTP 401"):
        decide("s", QUESTIONS,
               transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    with pytest.raises(DecisionError, match="malformed"):
        decide("s", QUESTIONS,
               transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"x": 1})))
