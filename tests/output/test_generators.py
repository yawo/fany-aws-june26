"""test_generators: gate PDFs — meeting pack / delta memo / screening (22/23/24).

Asserts each PDF renders (valid %PDF) and carries its defining content: the
meeting pack's response boxes + source footnotes, the memo's EBITDA movement,
the screening banner + coverage disclaimer, and French label variants.
"""

from __future__ import annotations

import io

from fany_config import (
    AdjustedFinancials,
    AdjustmentLine,
    FlagLine,
    ReportedFinancials,
    diff_analyses,
)
from fany_output.api.app import create_app
from fany_output.contracts import OutputContext
from fany_output.generators import delta_memo_pdf, meeting_pack_pdf, screening_pdf
from fastapi.testclient import TestClient
from pypdf import PdfReader

from tests.output.conftest import DEAL


def _text(pdf: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _flat(pdf: bytes) -> str:
    # Collapse whitespace so reportlab line-wraps don't break substring asserts.
    return " ".join(_text(pdf).split())


def test_meeting_pack_has_questions_and_footnotes(output_context: OutputContext) -> None:
    pdf = meeting_pack_pdf(output_context)
    assert pdf[:4] == b"%PDF"
    text = _flat(pdf)
    assert "Management Meeting Pack" in text
    assert "Question to ask management" in text
    assert "Management response" in text  # the blank response box label
    assert "[" in text  # a source footnote ref


def test_meeting_pack_french(output_context: OutputContext) -> None:
    text = _flat(meeting_pack_pdf(output_context, language="fr"))
    assert "Dossier de réunion de direction" in text
    assert "Question à poser à la direction" in text
    # The question body scaffolding is French too, not just the labels.
    assert "Concernant" in text
    assert "Merci de confirmer" in text


def test_screening_pack_has_disclaimer_and_coverage(output_context: OutputContext) -> None:
    text = _flat(screening_pdf(output_context))
    assert "SCREENING — NOT FULL FDD" in text
    assert "what was NOT analysed" in text


def test_screening_french(output_context: OutputContext) -> None:
    text = _flat(screening_pdf(output_context, language="fr"))
    assert "PRÉSÉLECTION" in text


def _af(ebitda: float, adjustments: list, flags: list) -> AdjustedFinancials:
    return AdjustedFinancials(
        deal_id=DEAL,
        run_id="run",
        reported=ReportedFinancials(deal_id=DEAL, ebitda=15.0),
        adjusted=ReportedFinancials(deal_id=DEAL, ebitda=ebitda),
        adjustments=adjustments,
        flags=flags,
        confidence=0.9,
    )


def _flag(cat: str) -> FlagLine:
    return FlagLine(
        deal_id=DEAL,
        target_ulid=cat,
        category=cat,
        materiality="high",
        confidence=0.8,
        recommended_verification="ask",
    )


def test_delta_memo_shows_ebitda_movement() -> None:
    a1 = AdjustmentLine(
        deal_id=DEAL,
        line_item_ulid="L1",
        delta_amount=-1.0,
        rationale="x",
        confidence=0.9,
        rule_id="R1",
        agent_name="expense",
    )
    v1 = _af(14.2, [a1], [_flag("related_party")])
    v2 = _af(12.9, [], [_flag("related_party"), _flag("going_concern")])
    diff = diff_analyses(v1, v2, from_version=1, to_version=2)
    text = _flat(delta_memo_pdf(diff))
    assert "Delta Memo" in text
    assert "Adjusted EBITDA" in text
    assert "going_concern" in text  # newly opened flag


def test_meeting_pack_endpoint(pack_service) -> None:
    client = TestClient(create_app(service=pack_service))
    r = client.post(f"/deals/{DEAL}/meeting-pack")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"


def test_diff_memo_endpoint(pack_service) -> None:
    client = TestClient(create_app(service=pack_service))
    v1 = _af(14.2, [], [_flag("related_party")]).model_dump(mode="json")
    v2 = _af(12.9, [], []).model_dump(mode="json")
    r = client.post(f"/deals/{DEAL}/diff/memo", json={"before": v1, "after": v2})
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"


# ---- LLM-written questions (Fable review P1 #10) ---------------------------


def test_meeting_pack_uses_llm_question_when_wired(output_context: OutputContext) -> None:
    from fany_output.generators import llm_question_fn

    calls: list[tuple[str, list[dict]]] = []

    def fake_chat(category: str, messages: list[dict]) -> str:
        calls.append((category, messages))
        return "How much of FY17 revenue depends on the related party?"

    pdf = meeting_pack_pdf(output_context, question_fn=llm_question_fn(chat=fake_chat))
    text = _flat(pdf)
    assert "How much of FY17 revenue depends on the related party?" in text
    assert calls and calls[0][0] == "judgment"
    # The prompt is grounded in the flag, not free-form.
    assert "Category:" in calls[0][1][0]["content"]


def test_meeting_pack_falls_back_to_template_on_llm_failure(
    output_context: OutputContext,
) -> None:
    from fany_output.generators import llm_question_fn

    def boom(category: str, messages: list[dict]) -> str:
        raise RuntimeError("LLM down")

    pdf = meeting_pack_pdf(output_context, question_fn=llm_question_fn(chat=boom))
    # Generation quality upgrades the prose; it never gates the pack.
    assert "Please confirm the treatment" in _flat(pdf)
