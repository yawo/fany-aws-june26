"""SEC / ESMA rule-candidate ingestion (AGENTS_04).

Parses SEC comment letters (HTML/XML from EDGAR) and ESMA enforcement
decisions into *draft* rule candidates with provenance. Candidates are
``status=draft`` and never enter a release without human review (EU AI Act
art. 14 human oversight).

The parsers are deliberately defensive: a malformed letter degrades to a
candidate with whatever fields could be extracted + the raw provenance, rather
than failing the whole batch. The point is to capture provenance (source URL,
filing id, section) so an analyst can triage, not to fully interpret the
letter.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fany_rules.rule import Rule, RuleAction, RuleActionType, RuleSource, RuleStatus

log = logging.getLogger("fany_rules.sec_esma")


@dataclass
class RuleCandidate:
    """A triage-ready candidate produced by ingestion (status=draft)."""

    rule: Rule
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule.model_dump(mode="json"),
            "provenance": dict(self.provenance),
        }


def _slug(text: str, maxlen: int = 60) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return text[:maxlen] or "untitled"


def _candidate_id(source: str, raw_id: str) -> str:
    return f"{source}.{_slug(raw_id)}"


def _default_condition() -> dict[str, Any]:
    # A placeholder condition that never fires on its own; an analyst must
    # replace it during review. This keeps the candidate structurally valid
    # (it loads against the schema) without pretending it is production-ready.
    return {"op": "and", "args": [{"op": "constant", "value": False}]}


def parse_sec_letter(
    html_or_xml: str,
    *,
    filing_id: str,
    source_url: str | None = None,
    accession_no: str | None = None,
) -> list[RuleCandidate]:
    """Parse a SEC comment-letter HTML/XML into draft rule candidates.

    EDGAR comment letters are semi-structured: numbered comments with a
    heading + body. We extract one candidate per comment heading, capturing
    the letter's filing id + section as provenance. A candidate is always
    ``status=draft`` + ``source=sec``; it never enters a release unreviewed.
    """
    candidates: list[RuleCandidate] = []
    # EDGAR letters typically number comments like "1.", "2.", "Comment 1.".
    # Match headings robustly across HTML/XML/plain text.
    text = re.sub(r"<[^>]+>", " ", html_or_xml)
    text = re.sub(r"\s+", " ", text)
    pattern = re.compile(
        r"(?:Comment\s*)?(\d{1,3})[.\)]\s+([A-Z][^.]{8,240}?)(?:[.]|\n|$)",
        re.IGNORECASE,
    )
    seen: set[str] = set()
    for match in pattern.finditer(text):
        number = match.group(1)
        summary = match.group(2).strip()
        raw_id = f"{filing_id}:{number}"
        if raw_id in seen:
            continue
        seen.add(raw_id)
        rule = Rule(
            id=_candidate_id("sec", raw_id),
            version="0.1.0",
            name=f"SEC comment {raw_id}",
            ifrs_ref="SEC_COMMENT",  # replaced by analyst with the cited IFRS
            condition=_default_condition(),
            action=RuleAction(
                type=RuleActionType.FLAG,
                category="sec_review",
                materiality="medium",
                recommended_verification=f"Review SEC comment {number} from filing {filing_id}.",
            ),
            rationale=summary[:500],
            source=RuleSource.SEC,
            status=RuleStatus.DRAFT,
        )
        candidates.append(
            RuleCandidate(
                rule=rule,
                provenance={
                    "source": "sec",
                    "filing_id": filing_id,
                    "accession_no": accession_no,
                    "source_url": source_url,
                    "comment_number": int(number),
                    "extracted_summary": summary,
                    "ingested_ts": datetime.now(UTC).isoformat(),
                },
            )
        )
    return candidates


def parse_esma_decision(
    text: str,
    *,
    case_id: str,
    source_url: str | None = None,
    jurisdiction: str | None = None,
) -> list[RuleCandidate]:
    """Parse an ESMA enforcement decision text into draft rule candidates.

    ESMA decisions are prose-heavy; we extract candidate flags keyed by the
    decision's case id + the article headings the decision cites. As with SEC,
    candidates are always ``status=draft`` + ``source=esma``.
    """
    candidates: list[RuleCandidate] = []
    clean = re.sub(r"<[^>]+>", " ", text)
    clean = re.sub(r"\s+", " ", clean)
    # ESMA decisions reference articles like "Article X" or numbered findings.
    pattern = re.compile(
        r"(?:Article\s+)(\d{1,3}(?:\(\d+\))?)\s*[—\-:]?\s*([A-Z][^.]{8,240}?)(?:[.]|\n|$)",
        re.IGNORECASE,
    )
    seen: set[str] = set()
    for match in pattern.finditer(clean):
        article = match.group(1)
        summary = match.group(2).strip()
        raw_id = f"{case_id}:art{article}"
        if raw_id in seen:
            continue
        seen.add(raw_id)
        rule = Rule(
            id=_candidate_id("esma", raw_id),
            version="0.1.0",
            name=f"ESMA decision {raw_id}",
            ifrs_ref=f"ESMA_ART_{article}",
            condition=_default_condition(),
            action=RuleAction(
                type=RuleActionType.FLAG,
                category="esma_review",
                materiality="high",
                recommended_verification=(
                    f"Review ESMA decision {case_id} Article {article} ({jurisdiction or 'EU'})."
                ),
            ),
            rationale=summary[:500],
            source=RuleSource.ESMA,
            status=RuleStatus.DRAFT,
        )
        candidates.append(
            RuleCandidate(
                rule=rule,
                provenance={
                    "source": "esma",
                    "case_id": case_id,
                    "jurisdiction": jurisdiction,
                    "source_url": source_url,
                    "article": article,
                    "extracted_summary": summary,
                    "ingested_ts": datetime.now(UTC).isoformat(),
                },
            )
        )
    return candidates
