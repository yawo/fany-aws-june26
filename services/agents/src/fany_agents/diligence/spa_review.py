"""SPA financial-mechanics workstream (DD Milestone 11).

Negotiation support for counsel, not legal advice. Issues are generated
only from accepted/reviewed FDD findings; without SPA/term-sheet inputs the
output is a term-sheet-level checklist with open inputs, never document
review claims. No jurisdictional market practice is asserted without a
dated source or counsel confirmation (contract-enforced).
"""

from __future__ import annotations

from fany_config.diligence import (
    DiligenceFinding,
    IntegrityCheckResult,
    OpenItem,
    PriceDestination,
    SpaAssessment,
    SpaInputs,
    SpaIssue,
    SpaRouting,
    StageStatus,
    WorkstreamId,
)
from fany_config.ids import deterministic_id

from fany_agents.diligence.financial_dd import support_grade_for_refs

_CATEGORY = {
    PriceDestination.NET_DEBT: "net_debt",
    PriceDestination.WORKING_CAPITAL: "nwc",
    PriceDestination.EBITDA_ADJUSTMENT: "ebitda",
}
_RISK_CATEGORIES = ("tax", "litigation", "legal", "environmental", "pension")


def _routing(finding: DiligenceFinding) -> SpaRouting:
    if finding.price_destination is PriceDestination.INDEMNITY:
        return SpaRouting.INDEMNITY
    if finding.price_destination is PriceDestination.WARRANTY:
        return SpaRouting.WARRANTY
    quantified = finding.amount is not None or (
        finding.amount_low is not None and finding.amount_high is not None
    )
    if quantified and finding.currency and finding.period:
        # Known but uncertain (range / low confidence) -> indemnity;
        # known quantified -> price mechanism / definitions.
        if finding.amount is None or finding.confidence < 0.7:
            return SpaRouting.INDEMNITY
        return SpaRouting.PRICE
    if any(token in finding.category.lower() for token in _RISK_CATEGORIES):
        return SpaRouting.WARRANTY
    return SpaRouting.OPEN_QUESTION


def _double_count_checks(
    issues: list[SpaIssue], findings: list[DiligenceFinding]
) -> list[IntegrityCheckResult]:
    """Net debt vs NWC categories must be mutually exclusive (M11.3)."""
    checks: list[IntegrityCheckResult] = []
    by_category: dict[str, list[SpaIssue]] = {}
    for issue in issues:
        by_category.setdefault(issue.category, []).append(issue)
    net_debt = by_category.get("net_debt", [])
    nwc = by_category.get("nwc", [])
    overlap_ids = {i.finding_id for i in net_debt} & {i.finding_id for i in nwc}
    checks.append(
        IntegrityCheckResult(
            check_id="net_debt_nwc_mutually_exclusive",
            status="fail" if overlap_ids else "pass",
            detail=(
                f"findings in both net debt and NWC: {sorted(overlap_ids)}"
                if overlap_ids
                else "no finding classified as both net debt and NWC"
            ),
        )
    )
    # Same underlying adjustment feeding both categories = double count risk.
    adj_by_finding = {str(f.id): set(f.related_adjustment_ulids) for f in findings}
    shared: set[str] = set()
    for nd in net_debt:
        for wc in nwc:
            shared |= adj_by_finding.get(nd.finding_id, set()) & adj_by_finding.get(
                wc.finding_id, set()
            )
    checks.append(
        IntegrityCheckResult(
            check_id="net_debt_nwc_shared_adjustments",
            status="fail" if shared else "pass",
            detail=(
                f"adjustments feeding both net debt and NWC: {sorted(shared)}"
                if shared
                else "no shared adjustment across net debt and NWC"
            ),
        )
    )
    missing_basis = [
        i.finding_id for i in issues if i.amount is not None and (not i.currency or not i.period)
    ]
    checks.append(
        IntegrityCheckResult(
            check_id="explicit_currency_period",
            status="fail" if missing_basis else "pass",
            detail=(
                f"quantified issues missing currency/period: {missing_basis}"
                if missing_basis
                else "quantified issues carry explicit currency and period"
            ),
        )
    )
    return checks


def build_spa_assessment(
    *,
    inputs: SpaInputs | None,
    run_findings: list[DiligenceFinding],
    run_id: str,
) -> tuple[SpaAssessment, StageStatus, str, list[OpenItem]]:
    """Build the SPA issue register or an honest term-sheet checklist."""
    si = inputs or SpaInputs()
    open_items: list[OpenItem] = []

    def _open(key: str, title: str, why: str) -> None:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "spa_review", key),
                title=title,
                why_it_matters=why,
                blocking_workstreams=[WorkstreamId.SPA_REVIEW],
            )
        )

    missing: list[str] = []
    if si.side is None:
        missing.append("side")
    if not si.jurisdiction:
        missing.append("governing_jurisdiction")
    if not si.price_mechanism:
        missing.append("price_mechanism")
    if not si.client_priorities:
        missing.append("client_priorities")
    has_spa = bool(si.spa_source_refs)
    has_term_sheet = bool(si.term_sheet_source_refs)
    if not has_spa and not has_term_sheet:
        missing.append("spa_or_term_sheet_source_refs")
    for name in missing:
        _open(
            f"missing_{name}",
            f"SPA input missing: {name}",
            "Term-sheet-level guidance only until SPA inputs are supplied",
        )

    # Accepted findings only: supplied reviewed register + any accepted in run.
    accepted: dict[str, DiligenceFinding] = {str(f.id): f for f in si.accepted_findings}
    for finding in run_findings:
        if finding.status.value == "accepted":
            accepted.setdefault(str(finding.id), finding)
    if not accepted:
        _open(
            "accepted_findings",
            "No accepted FDD findings supplied for SPA issue generation",
            "SPA issues are generated only from accepted/reviewed findings",
        )

    positions = {p.finding_id: p for p in si.positions}
    issues: list[SpaIssue] = []
    for finding in accepted.values():
        position = positions.get(str(finding.id))
        category = _CATEGORY.get(finding.price_destination, "other")
        issues.append(
            SpaIssue(
                id=deterministic_id(run_id, "spa_issue", str(finding.id)),
                finding_id=str(finding.id),
                definition=finding.title,
                category=category,
                amount=finding.amount,
                amount_low=finding.amount_low,
                amount_high=finding.amount_high,
                currency=finding.currency,
                period=finding.period,
                evidence_refs=finding.source_refs,
                # F3: inherit the accepted finding's grade when it carries
                # one; otherwise derive from its evidence refs with the
                # same provenance-only rule as the FDD register (F2).
                support_grade=finding.support_grade
                or support_grade_for_refs(finding.source_refs),
                seller_position=position.seller_position if position else None,
                buyer_position=position.buyer_position if position else None,
                mechanism=si.price_mechanism,
                priority=position.priority if position else "medium",
                routing=_routing(finding),
                counsel_question=(
                    f"Counsel question: confirm how '{finding.title}' is defined "
                    f"and treated under the {si.price_mechanism or 'selected'} "
                    "price mechanism, and which schedule it belongs in."
                ),
            )
        )

    checks = _double_count_checks(issues, list(accepted.values()))
    failed = [c for c in checks if c.status == "fail"]
    level = (
        "document_review"
        if has_spa
        else "term_sheet"
        if has_term_sheet or missing
        else "term_sheet"
    )

    if not accepted and missing:
        status, stage = "blocked", StageStatus.BLOCKED
        reason = "no SPA/term-sheet inputs and no accepted findings; checklist only"
    elif missing or failed or not accepted:
        status, stage = "partial", StageStatus.PARTIAL
        reason = (
            f"missing inputs: {', '.join(missing)}"
            if missing
            else f"double-count check failed: {failed[0].check_id}"
            if failed
            else "no accepted findings"
        )
    else:
        status, stage = "complete", StageStatus.COMPLETE
        reason = f"{level} issue register from {len(issues)} accepted finding(s)"

    assessment = SpaAssessment(
        status=status,
        level=level,
        side=si.side.value if si.side else None,
        jurisdiction=si.jurisdiction,
        price_mechanism=si.price_mechanism,
        missing_inputs=missing,
        issues=issues,
        double_count_checks=checks,
        market_practice_claims=si.market_practice_claims,
    )
    return assessment, stage, reason, open_items


__all__ = ["build_spa_assessment"]
