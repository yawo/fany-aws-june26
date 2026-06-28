"""Annual report fixture → kind=annual_report; threshold + fallback behaviour."""

from __future__ import annotations

from fany_ingestion.classifier import CONFIDENCE_THRESHOLD, classify


def test_annual_report_classified() -> None:
    text = "This is the Annual Report 2023 of ACME GmbH"
    c = classify(text)
    assert c.kind == "annual_report"
    assert c.confidence >= CONFIDENCE_THRESHOLD
    assert c.via == "rule"


def test_interim_classified() -> None:
    assert classify("Interim half-year report H1 2023").kind == "interim"


def test_audit_opinion_classified() -> None:
    assert (
        classify("Independent auditor's report on the financial statements").kind == "audit_opinion"
    )


def test_low_confidence_falls_back_to_other() -> None:
    text = "Lorem ipsum dolor sit amet, consectetur adipiscing elit."
    c = classify(text)
    assert c.kind == "other"
    assert c.confidence < CONFIDENCE_THRESHOLD


def test_llm_fallback_invoked_when_rule_unconfident() -> None:
    calls: list[str] = []

    def fallback(text: str) -> tuple[str, float]:
        calls.append(text)
        return ("news", 0.95)

    c = classify("random unstructured text with no keywords", llm_fallback=fallback)
    assert c.kind == "news"
    assert c.via == "llm"
    assert calls  # fallback was actually consulted


def test_llm_fallback_failure_returns_rule_or_other() -> None:
    def boom(text: str) -> tuple[str, float]:
        raise RuntimeError("llm down")

    c = classify("random text no keywords", llm_fallback=boom)
    assert c.kind in {"other", "news"}
