"""SYNTHETIC finding-quality rubric evaluation (DD §13).

Fifteen sampled cases: every implemented workstream x {positive,
conflicting/ambiguous, missing-evidence}. Each case runs the real
deterministic workstream code over the SYNTHETIC fixtures and is scored
0-2 on the six checklist dimensions. Scores are *earned*: every dimension
is two boolean checks computed from the actual result against
hand-calculated expectations, never hand-entered.

Two independent scoring passes are implemented:

- Scorer A (rule-based): reads the typed ``DiligenceResult`` object.
- Scorer B (assertion-based): re-parses the serialized JSON payload and
  the rendered report section (``build_diligence_section``) and checks the
  same criteria from that representation only.

This is NOT human double review: both passes are deterministic code by the
same author, so the checklist's independent-reviewer item stays unticked.
The two passes still catch representation drift (object vs persisted JSON
vs report), and any disagreement is recorded in the results file and
fails the test suite until resolved.

Regenerate the committed results after an intentional behaviour change:

    python -m tests.diligence.evaluation.rubric

then review the diff like any other golden file.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fany_agents.diligence import execute_diligence
from fany_agents.diligence.review import apply_finding_review
from fany_config.diligence import DiligenceResult, FindingStatus
from fany_diligence import parse_workbook, reconcile_workbooks
from fany_output.diligence_section import build_diligence_section

from tests.diligence.evaluation import synthetic_fixtures as fx

DIMENSIONS = (
    "factual_accuracy",
    "citation_support",
    "evidence_grading",
    "missing_conflicting_handling",
    "conclusion_follows_evidence",
    "audit_reproducibility",
)
CRITICAL_DIMENSIONS = ("factual_accuracy", "citation_support", "missing_conflicting_handling")
CONDITIONS = ("positive", "conflicting", "missing_evidence")
RESULTS_PATH = Path(__file__).with_name("rubric_results.json")


@dataclass(frozen=True)
class Case:
    case_id: str
    workstream: str
    condition: str
    expected_stage: str
    expected_headline: Any
    run: Callable[[], DiligenceResult]
    headline: Callable[[DiligenceResult], Any]
    arithmetic_ok: Callable[[DiligenceResult], bool]
    evidence_note: str


def _recon(rows: list[list[Any]], document_id: str) -> Any:
    return reconcile_workbooks(
        [parse_workbook(fx.synthetic_tb_bytes(rows), "synthetic_tb.xlsx", document_id=document_id)],
        expected_periods=["2024-12"],
    )


def _execute(request: dict[str, Any], **kw: Any) -> DiligenceResult:
    return execute_diligence(
        request_snapshot=copy.deepcopy(request),
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        adjusted_financials=copy.deepcopy(fx.ADJUSTED),
        graph_slice=copy.deepcopy(fx.GRAPH),
        **kw,
    )


def _stage(result: DiligenceResult, workstream: str) -> str:
    return next(s.status.value for s in result.stages if s.workstream.value == workstream)


def _finding(result: DiligenceResult, category: str) -> Any:
    return next((f for f in result.findings if f.category == category), None)


def _cases() -> list[Case]:
    base = {"workflow": "financial_dd", "context": fx.CONTEXT}
    commercial = {"workflow": "full_dd", "workstreams": ["commercial_dd"], "context": fx.CONTEXT}
    lbo = {"workflow": "full_dd", "workstreams": ["lbo_review"], "context": fx.CONTEXT}
    spa = {"workflow": "full_dd", "workstreams": ["spa_review"], "context": fx.CONTEXT}

    def fdd_conflicting() -> DiligenceResult:
        """Cited adjustment + cited flag, flag disputed by a reviewer."""
        result = _execute(base)
        flag = _finding(result, "revenue_recognition")
        payload, _, _, changed = apply_finding_review(
            result.model_dump(mode="json"),
            deal_id=fx.DEAL,
            run_id=fx.RUN,
            finding_id=str(flag.id),
            status=FindingStatus.DISPUTED,
            reviewer="partner-1",
            reviewer_note="SYNTHETIC cut-off evidence conflicts with schedule",
            note_provided=True,
        )
        assert changed
        return DiligenceResult.model_validate(payload)

    def fdd_missing() -> DiligenceResult:
        return execute_diligence(
            request_snapshot=copy.deepcopy(base),
            deal_id=fx.DEAL,
            run_id=fx.RUN,
            adjusted_financials=None,
            graph_slice=copy.deepcopy(fx.GRAPH),
        )

    def data_room_missing() -> DiligenceResult:
        return execute_diligence(
            request_snapshot=copy.deepcopy(base),
            deal_id=fx.DEAL,
            run_id=fx.RUN,
            adjusted_financials=None,
            graph_slice={"nodes": [], "edges": []},
        )

    return [
        # ---------------------------------------------------------- data_room
        Case(
            "data_room.positive", "data_room", "positive", "complete", "high",
            lambda: _execute(base, reconciliation=_recon(fx.TB_BALANCED, fx.DOC_SCHEDULE)),
            lambda r: r.reconciliation_assessment.reliability.value,  # type: ignore[union-attr]
            lambda r: any(
                c.kind == "tb_debit_credit" and (c.left, c.right, c.difference) == ("1500", "1500", "0")
                for c in r.reconciliation_assessment.checks  # type: ignore[union-attr]
            ),
            "SYNTHETIC TB debit=credit=1500, sheet TB cells A3:E6",
        ),
        Case(
            "data_room.conflicting", "data_room", "conflicting", "partial", "low",
            lambda: _execute(base, reconciliation=_recon(fx.TB_UNBALANCED, fx.DOC_SCHEDULE)),
            lambda r: r.reconciliation_assessment.reliability.value,  # type: ignore[union-attr]
            lambda r: (_finding(r, "reconciliation").amount == 250.0),
            "SYNTHETIC TB debit 1750 vs credit 1500, seeded difference +250",
        ),
        Case(
            "data_room.missing_evidence", "data_room", "missing_evidence", "blocked", "blocked",
            data_room_missing,
            lambda r: (r.ingestion_assessment or {}).get("readiness"),
            lambda r: r.findings == [],
            "No documents, no line items: nothing may be invented",
        ),
        # ------------------------------------------------------- financial_dd
        Case(
            "financial_dd.positive", "financial_dd", "positive", "complete", -800_000.0,
            lambda: _execute(base),
            lambda r: _finding(r, "unclassified").price_impact_amount,
            lambda r: (
                _finding(r, "unclassified").amount == -100_000.0
                and _finding(r, "unclassified").price_impact_amount
                == _finding(r, "unclassified").amount * 8.0
            ),
            "SYNTHETIC adjustment -100,000 x 8.0 multiple, cited p.7",
        ),
        Case(
            "financial_dd.conflicting", "financial_dd", "conflicting", "complete", "disputed",
            fdd_conflicting,
            lambda r: _finding(r, "revenue_recognition").status.value,
            lambda r: _finding(r, "revenue_recognition").amount is None,
            "Cited flag disputed by reviewer; no flag amount invented",
        ),
        Case(
            "financial_dd.missing_evidence", "financial_dd", "missing_evidence", "blocked", "blocked",
            fdd_missing,
            lambda r: _stage(r, "financial_dd"),
            lambda r: r.findings == [] and r.conclusion_status.value == "not_assessed",
            "No adjusted financials: register stays empty, conclusion not assessed",
        ),
        # ------------------------------------------------------ commercial_dd
        Case(
            "commercial_dd.positive", "commercial_dd", "positive", "complete", 1_200_000.0,
            lambda: _execute({**commercial, "commercial_inputs": fx.COMMERCIAL_FULL}),
            lambda r: r.commercial_case.bottom_up_total,  # type: ignore[union-attr]
            lambda r: (
                r.commercial_case.bottom_up_total == 10000 * 0.1 * 1200  # type: ignore[union-attr]
                and r.commercial_case.bottom_up_total != r.commercial_case.target_revenue  # type: ignore[union-attr]
            ),
            "SYNTHETIC bottom-up 10,000 x 10% x 1,200, separate from target revenue",
        ),
        Case(
            "commercial_dd.conflicting", "commercial_dd", "conflicting", "partial", "unsupported",
            lambda: _execute({**commercial, "commercial_inputs": fx.COMMERCIAL_CONFLICTING}),
            lambda r: r.commercial_case.drivers[0].status.value,  # type: ignore[union-attr]
            lambda r: abs(r.commercial_case.drivers[0].backtest_variance_pct - 0.6) < 1e-9,  # type: ignore[union-attr]
            "Assumption +60% vs history (variance 0.60) plus stale S2 claim",
        ),
        Case(
            "commercial_dd.missing_evidence", "commercial_dd", "missing_evidence", "blocked", "blocked",
            lambda: _execute(commercial),
            lambda r: r.commercial_case.status,  # type: ignore[union-attr]
            lambda r: (
                r.commercial_case.drivers == []  # type: ignore[union-attr]
                and r.commercial_case.research_performed is False  # type: ignore[union-attr]
            ),
            "No provider, no evidence: blocked with request list, no invented research",
        ),
        # ---------------------------------------------------------- lbo_review
        Case(
            "lbo_review.positive", "lbo_review", "positive", "complete", 250_000.0,
            lambda: _execute(
                {**lbo, "model_inputs": fx.MODEL_FULL},
                reconciliation=_recon(fx.TB_BALANCED, fx.DOC_SCHEDULE),
            ),
            lambda r: next(i.value for i in r.model_assessment.inputs if i.name == "net_debt"),  # type: ignore[union-attr]
            lambda r: next(
                i.value for i in r.model_assessment.inputs if i.name == "adjusted_ebitda"  # type: ignore[union-attr]
            )
            == 900_000.0,  # adjusted, never reported/seller 1,000,000
            "Reviewed lender schedules; adjusted EBITDA 900,000 not reported 1,000,000",
        ),
        Case(
            "lbo_review.conflicting", "lbo_review", "conflicting", "blocked", "sources_equals_uses:fail",
            lambda: _execute(
                {
                    **lbo,
                    "model_inputs": {
                        **fx.MODEL_FULL,
                        "sources": {"debt": 400_000.0, "equity": 300_000.0},
                        "uses": {"purchase": 800_000.0},
                    },
                },
                reconciliation=_recon(fx.TB_BALANCED, fx.DOC_SCHEDULE),
            ),
            lambda r: next(
                f"{c.check_id}:{c.status}"
                for c in r.model_assessment.integrity_checks  # type: ignore[union-attr]
                if c.check_id == "sources_equals_uses"
            ),
            lambda r: next(
                c.actual for c in r.model_assessment.integrity_checks  # type: ignore[union-attr]
                if c.check_id == "sources_equals_uses"
            )
            == 700_000.0,
            "Sources 700,000 vs uses 800,000: integrity failure blocks",
        ),
        Case(
            "lbo_review.missing_evidence", "lbo_review", "missing_evidence", "partial", "net_debt",
            lambda: _execute(lbo),
            lambda r: r.model_assessment.missing_inputs[0],  # type: ignore[union-attr]
            lambda r: (
                # entry_multiple is supplied by the context deal multiple.
                set(r.model_assessment.missing_inputs)  # type: ignore[union-attr]
                == {"net_debt", "nwc", "capex", "target_irr_hurdle"}
                and r.model_assessment.irr is None  # type: ignore[union-attr]
            ),
            "No schedules/hurdle: missing listed, seller figures not substituted",
        ),
        # ---------------------------------------------------------- spa_review
        Case(
            "spa_review.positive", "spa_review", "positive", "complete", 50_000.0,
            lambda: _execute({**spa, "spa_inputs": fx.SPA_FULL}),
            lambda r: next(
                i.amount for i in r.spa_assessment.issues if i.routing.value == "price"  # type: ignore[union-attr]
            ),
            lambda r: {i.routing.value for i in r.spa_assessment.issues}  # type: ignore[union-attr]
            == {"price", "indemnity", "warranty"},
            "Accepted findings route price/indemnity/warranty; amount = finding amount",
        ),
        Case(
            "spa_review.conflicting", "spa_review", "conflicting", "partial", "fail",
            lambda: _execute({**spa, "spa_inputs": fx.SPA_DOUBLE_COUNT}),
            lambda r: next(
                c.status
                for c in r.spa_assessment.double_count_checks  # type: ignore[union-attr]
                if c.check_id == "net_debt_nwc_shared_adjustments"
            ),
            lambda r: _stage(r, "spa_review") == "partial",
            "Same adjustment in net debt and NWC: double count detected",
        ),
        Case(
            "spa_review.missing_evidence", "spa_review", "missing_evidence", "blocked", "term_sheet",
            lambda: _execute(spa),
            lambda r: r.spa_assessment.level,  # type: ignore[union-attr]
            lambda r: r.spa_assessment.issues == [],  # type: ignore[union-attr]
            "No SPA/term sheet: checklist only, never document-review claims",
        ),
    ]


# --------------------------------------------------------------- scorer A
def _refs_resolve(result: DiligenceResult) -> tuple[bool, bool]:
    """(any resolvable citation, precise location) over finding refs."""
    refs = [ref for f in result.findings for ref in f.source_refs]
    resolvable = any(ref.document_id in {fx.DOC_STATEMENT, fx.DOC_SCHEDULE} for ref in refs)
    precise = any(
        ref.page is not None or (ref.sheet and ref.cell_range) for ref in refs
    )
    return resolvable, precise


def _grade_present(case: Case, result: DiligenceResult) -> bool:
    if case.workstream == "data_room":
        recon = result.reconciliation_assessment
        return bool(recon and recon.mappings and all(m.rule_id for m in recon.mappings))
    if case.workstream == "financial_dd":
        # F2: register populates FDD support grades from provenance.
        return any(f.support_grade is not None for f in result.findings)
    if case.workstream == "commercial_dd":
        case_obj = result.commercial_case
        return bool(case_obj and case_obj.market_claims and case_obj.market_claims[0].grade)
    if case.workstream == "lbo_review":
        assessment = result.model_assessment
        return bool(assessment and any(i.support_grade for i in assessment.inputs))
    # F3: SpaIssue carries the FDD support grade of its accepted finding.
    assessment = result.spa_assessment
    return bool(assessment and any(i.support_grade for i in assessment.issues))


def _open_item_surfaced(case: Case, result: DiligenceResult) -> tuple[bool, bool]:
    titles = " ".join(item.title.lower() for item in result.open_items)
    if case.condition == "positive":
        # No spurious blocking request; downstream consequence is clean.
        clean = not any(
            case.workstream in [ws.value for ws in item.blocking_workstreams]
            for item in result.open_items
        )
        return clean, _stage(result, case.workstream) == "complete"
    surfaced = bool(result.open_items) or any(
        f.status.value in {"disputed", "not_assessed"} for f in result.findings
    ) or _stage(result, case.workstream) in {"blocked", "partial"}
    consequence = bool(titles) or any(
        item.why_it_matters for item in result.open_items
    ) or _stage(result, case.workstream) in {"blocked", "partial"}
    return surfaced, consequence


def _no_overclaim(case: Case, result: DiligenceResult) -> bool:
    if case.workstream == "commercial_dd":
        case_obj = result.commercial_case
        return bool(case_obj) and (
            case_obj.flows_to_fdd_lbo is (case.condition == "positive")  # type: ignore[union-attr]
        )
    if case.workstream == "lbo_review":
        return result.model_assessment.irr is None  # type: ignore[union-attr]
    if case.workstream == "spa_review":
        return "not legal advice" in result.spa_assessment.label  # type: ignore[union-attr]
    if case.workstream == "financial_dd":
        return result.conclusion_status.value != "supported" or case.condition == "positive"
    recon = result.reconciliation_assessment
    return recon is None or recon.conditional is (case.condition != "positive")


def _deterministic_ids(case: Case, first: DiligenceResult) -> bool:
    second = case.run()
    return [str(f.id) for f in first.findings] == [str(f.id) for f in second.findings] and [
        str(o.id) for o in first.open_items
    ] == [str(o.id) for o in second.open_items]


def score_a(case: Case, result: DiligenceResult) -> dict[str, list[bool]]:
    resolvable, precise = _refs_resolve(result)
    uncited_numeric = any(f.amount is not None and not f.source_refs for f in result.findings)
    if case.workstream == "commercial_dd" and result.commercial_case:
        claims = result.commercial_case.market_claims
        resolvable = resolvable or bool(claims and claims[0].source_url)
        precise = precise or bool(claims and claims[0].published_on and claims[0].retrieved_on)
    if case.workstream == "lbo_review" and result.model_assessment:
        refs = [ref for i in result.model_assessment.inputs for ref in i.source_refs]
        resolvable = resolvable or any(ref.document_id == fx.DOC_SCHEDULE for ref in refs)
        precise = precise or any(ref.sheet and ref.cell_range for ref in refs)
    if case.workstream == "spa_review" and result.spa_assessment:
        refs = [ref for i in result.spa_assessment.issues for ref in i.evidence_refs]
        resolvable = resolvable or any(ref.document_id == fx.DOC_SCHEDULE for ref in refs)
        precise = precise or any(ref.sheet and ref.cell_range for ref in refs)
    if case.condition == "missing_evidence":
        # Nothing claimed: no uncited number (pass), but no precise
        # location exists to award the second citation point.
        resolvable, precise = not uncited_numeric, False
    surfaced, consequence = _open_item_surfaced(case, result)
    versions = bool(result.workflow_version) and all(
        wr.skill_version and wr.prompt_template_version for wr in result.workstream_results
    )
    return {
        "factual_accuracy": [case.headline(result) == case.expected_headline, case.arithmetic_ok(result)],
        "citation_support": [resolvable and not uncited_numeric, precise],
        "evidence_grading": [
            _grade_present(case, result),
            # Grade/verdict is a separate field from confidence/status.
            _stage(result, case.workstream) == case.expected_stage,
        ],
        "missing_conflicting_handling": [surfaced, consequence],
        "conclusion_follows_evidence": [
            _stage(result, case.workstream) == case.expected_stage,
            _no_overclaim(case, result),
        ],
        "audit_reproducibility": [versions, _deterministic_ids(case, result)],
    }


# --------------------------------------------------------------- scorer B
def score_b(case: Case, result: DiligenceResult) -> dict[str, list[bool]]:
    """Independent pass over serialized JSON + rendered report section."""
    payload = json.loads(result.model_dump_json())
    section = build_diligence_section(payload)
    stage_row = next(s for s in section.stages if s.workstream == case.workstream)
    rendered_amounts_cited = all(
        row.amount is None or row.citations for row in section.findings
    )
    citation_text = " ".join(c for row in section.findings for c in row.citations)
    summaries = " ".join(section.workstream_summaries)
    if case.workstream == "commercial_dd":
        citation_text += summaries + json.dumps(payload.get("commercial_case") or {})
    if case.workstream in {"lbo_review", "spa_review"}:
        citation_text += summaries + json.dumps(
            payload.get("model_assessment") or payload.get("spa_assessment") or {}
        )
    precise = ("p.7" in citation_text or "TB!" in citation_text or "published_on" in citation_text)
    if case.condition == "missing_evidence":
        precise = False
    grade_text = json.dumps(payload)
    # Grade checks are scoped to the workstream's own payload section:
    # FDD findings now carry grades in every result, and an unscoped
    # whole-payload search would credit them to LBO inputs (F2).
    grade_present = {
        "data_room": '"rule_id": "pcg:' in grade_text or '"rule_id":"pcg:' in grade_text,
        "financial_dd": any(f.get("support_grade") for f in payload.get("findings") or []),
        "commercial_dd": '"grade": "S2"' in grade_text or '"grade":"S2"' in grade_text,
        "lbo_review": any(
            i.get("support_grade")
            for i in (payload.get("model_assessment") or {}).get("inputs") or []
        ),
        "spa_review": any(
            i.get("support_grade")
            for i in (payload.get("spa_assessment") or {}).get("issues") or []
        ),
    }[case.workstream]
    open_titles = " ".join(item.title.lower() for item in section.open_items)
    if case.condition == "positive":
        surfaced = stage_row.status == "complete"
        consequence = not any(
            case.workstream in item.blocking_workstreams for item in section.open_items
        )
    else:
        surfaced = bool(section.open_items) or stage_row.status in {"blocked", "partial"} or (
            section.finding_counts.get("disputed", 0) > 0
        )
        consequence = bool(open_titles) or stage_row.status in {"blocked", "partial"}
    headline_ok = case.headline(DiligenceResult.model_validate(payload)) == case.expected_headline
    arithmetic_ok = case.arithmetic_ok(DiligenceResult.model_validate(payload))
    second = json.loads(case.run().model_dump_json())
    ids_stable = [f["id"] for f in payload["findings"]] == [f["id"] for f in second["findings"]] and [
        o["id"] for o in payload["open_items"]
    ] == [o["id"] for o in second["open_items"]]
    return {
        "factual_accuracy": [headline_ok, arithmetic_ok],
        "citation_support": [rendered_amounts_cited and bool(citation_text or case.condition == "missing_evidence"), precise],
        "evidence_grading": [grade_present, stage_row.status == case.expected_stage],
        "missing_conflicting_handling": [surfaced, consequence],
        "conclusion_follows_evidence": [
            stage_row.status == case.expected_stage,
            section.conclusion_status != "supported" or case.condition == "positive"
            if case.workstream == "financial_dd"
            else True,
        ],
        "audit_reproducibility": [
            bool(payload["workflow_version"])
            and all(wr["skill_version"] for wr in payload["workstream_results"]),
            ids_stable,
        ],
    }


def evaluate_all() -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []
    for case in _cases():
        result = case.run()
        checks_a = score_a(case, result)
        checks_b = score_b(case, result)
        scores_a = {dim: sum(checks_a[dim]) for dim in DIMENSIONS}
        scores_b = {dim: sum(checks_b[dim]) for dim in DIMENSIONS}
        for dim in DIMENSIONS:
            if scores_a[dim] != scores_b[dim]:
                disagreements.append(
                    {"case": case.case_id, "dimension": dim, "scorer_a": scores_a[dim], "scorer_b": scores_b[dim]}
                )
        refs = sorted(
            {
                str(ref.document_id)
                for f in result.findings
                for ref in f.source_refs
                if ref.document_id
            }
        )
        cases.append(
            {
                "case": case.case_id,
                "workstream": case.workstream,
                "condition": case.condition,
                "stage_status": _stage(result, case.workstream),
                "headline": case.headline(result),
                "expected_headline": case.expected_headline,
                "source_evidence": refs,
                "evidence_note": case.evidence_note,
                "rationale": {
                    dim: f"A checks {checks_a[dim]}; B checks {checks_b[dim]}"
                    for dim in DIMENSIONS
                },
                "scores_scorer_a": scores_a,
                "scores_scorer_b": scores_b,
                "total_scorer_a": sum(scores_a.values()),
                "total_scorer_b": sum(scores_b.values()),
            }
        )
    workstreams: dict[str, Any] = {}
    for ws in sorted({c["workstream"] for c in cases}):
        rows = [c for c in cases if c["workstream"] == ws]
        workstreams[ws] = {
            "mean_total_scorer_a": round(sum(c["total_scorer_a"] for c in rows) / len(rows), 2),
            "mean_total_scorer_b": round(sum(c["total_scorer_b"] for c in rows) / len(rows), 2),
            "cases": [c["case"] for c in rows],
        }
    return {
        "synthetic": True,
        "fixture_version": fx.FIXTURE_VERSION,
        "evaluation_date": fx.EVALUATION_DATE,
        "workflow_version": "dd-0.1",
        "skill_version": "0.1.0",
        "reconciliation_version": "recon-v1",
        "note": (
            "SYNTHETIC fixtures only; not evidence of real extraction accuracy. "
            "Two deterministic scoring passes (object vs serialized/report), "
            "not independent human double review."
        ),
        "dimensions": list(DIMENSIONS),
        "workstreams": workstreams,
        "disagreements": disagreements,
        "cases": cases,
    }


def main() -> None:  # pragma: no cover - manual regeneration entry point
    RESULTS_PATH.write_text(json.dumps(evaluate_all(), indent=2, sort_keys=True) + "\n")
    print(f"wrote {RESULTS_PATH}")


if __name__ == "__main__":  # pragma: no cover
    main()
