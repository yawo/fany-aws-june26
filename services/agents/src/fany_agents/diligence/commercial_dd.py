"""Commercial DD workstream (DD Milestone 10).

Deterministic assessment of user-supplied commercial evidence only. With no
configured external research provider and no supplied evidence the result is
``blocked``/``not_assessed`` plus a request list — never invented research,
market sizes, or customer calls (plan §3 rules 4/5/7, M10 acceptance).

External queries, when a provider is configured in a later rollout step,
may carry the target **code name only**: :func:`build_external_query`
accepts no target identity or data-room content by construction.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from fany_config.diligence import (
    CommercialCase,
    CommercialInputs,
    DriverAssessment,
    DriverStatus,
    OpenItem,
    PlanDriver,
    StageStatus,
    WorkstreamId,
)
from fany_config.ids import deterministic_id

_CODE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{1,63}$")
_STALE_DAYS = 3 * 365


def build_external_query(*, code_name: str, topic: str, geography: str) -> dict[str, Any]:
    """Build a provider query payload carrying the code name only.

    There is deliberately no parameter for target identity, deal ID, or
    data-room content, so confidential material cannot leak into a query.
    """
    if not _CODE_NAME_RE.match(code_name):
        raise ValueError("code_name must be a short anonymized project code name")
    if "@" in topic or "://" in topic:
        raise ValueError("external query topic must not contain identifiers or URLs")
    return {
        "code_name": code_name,
        "topic": topic.strip(),
        "geography": geography.strip(),
        "confidentiality": "code_name_only",
    }


def _assess_driver(driver: PlanDriver) -> DriverAssessment:
    variance: float | None = None
    if driver.management_assumption is not None and driver.historical_actual:
        variance = (driver.management_assumption - driver.historical_actual) / abs(
            driver.historical_actual
        )
    has_evidence = bool(driver.evidence_refs)
    if driver.management_assumption is None:
        status, rationale = DriverStatus.NOT_ASSESSED, "no management assumption supplied"
    elif not has_evidence:
        status, rationale = DriverStatus.UNSUPPORTED, "assumption without evidence refs"
    elif variance is None:
        status, rationale = DriverStatus.PARTIAL, "evidence present, no historical back-test"
    elif abs(variance) <= 0.10:
        status, rationale = DriverStatus.SUPPORTED, "back-test within 10% with evidence"
    elif abs(variance) <= 0.25:
        status, rationale = DriverStatus.PARTIAL, "back-test variance 10-25%"
    else:
        status, rationale = DriverStatus.UNSUPPORTED, "back-test variance above 25%"
    return DriverAssessment(
        driver=driver, status=status, backtest_variance_pct=variance, rationale=rationale
    )


def build_commercial_case(
    *,
    inputs: CommercialInputs | None,
    run_id: str,
    today: date | None = None,
) -> tuple[CommercialCase, StageStatus, str, list[OpenItem]]:
    """Assess supplied commercial evidence; blocked when there is none."""
    ci = inputs or CommercialInputs()
    open_items: list[OpenItem] = []

    def _open(key: str, title: str, why: str) -> None:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "commercial_dd", key),
                title=title,
                why_it_matters=why,
                blocking_workstreams=[WorkstreamId.COMMERCIAL_DD],
            )
        )

    drivers = [_assess_driver(d) for d in ci.plan_drivers]
    if not ci.plan_drivers:
        _open(
            "plan_drivers",
            "Supply management plan drivers with historical back-tests",
            "Revenue plan cannot be assessed without drivers and evidence",
        )
    if not ci.market_claims and not ci.research_performed:
        _open(
            "external_evidence",
            "No external market evidence supplied and no research provider run",
            "Market claims stay not assessed; the app does not invent research",
        )
    if not ci.customer_evidence:
        _open(
            "customer_evidence",
            "Supply coded customer reference/survey evidence or a call plan",
            "Customer evidence is never fabricated; anonymized IDs only",
        )
    if not ci.code_name:
        _open(
            "code_name",
            "Set a target code name for any external research",
            "External queries must never carry target identity or data-room content",
        )

    reference = today or date.today()
    stale = [str(c.id) for c in ci.market_claims if (reference - c.published_on).days > _STALE_DAYS]
    if stale:
        _open(
            "stale_claims",
            f"{len(stale)} market claim(s) older than 3 years",
            "Stale market evidence weakens the commercial case",
        )

    bottom_up_total: float | None = None
    bottom_up_currency: str | None = None
    if ci.bottom_up_segments:
        currencies = {s.currency for s in ci.bottom_up_segments}
        if len(currencies) == 1:
            bottom_up_currency = next(iter(currencies))
            bottom_up_total = sum(
                s.accounts * s.penetration * s.annual_price for s in ci.bottom_up_segments
            )
        else:
            _open(
                "bottom_up_currency",
                "Bottom-up segments mix currencies; total not assessed",
                "Market size must be single-currency and inspectable",
            )

    has_evidence = bool(ci.plan_drivers or ci.market_claims or ci.customer_evidence)
    unsupported = [d for d in drivers if d.status is DriverStatus.UNSUPPORTED]
    if not has_evidence:
        status, stage = "blocked", StageStatus.BLOCKED
        reason = "no commercial evidence supplied; CDD not assessed (no provider run)"
    elif unsupported or stale or not ci.customer_evidence or not ci.market_claims:
        status, stage = "partial", StageStatus.PARTIAL
        reason = "commercial evidence incomplete or unsupported drivers remain"
    else:
        status, stage = "complete", StageStatus.COMPLETE
        reason = "plan drivers, market claims and customer evidence assessed"

    reviewed = bool(ci.reviewed and ci.reviewer)
    if has_evidence and not reviewed:
        _open(
            "review",
            "Commercial case not reviewed; it does not flow into FDD/LBO",
            "Only reviewed commercial cases feed downstream workstreams",
        )

    case = CommercialCase(
        status=status,
        code_name=ci.code_name,
        drivers=drivers,
        market_claims=ci.market_claims,
        stale_claim_ids=stale,
        customer_evidence=ci.customer_evidence,
        bottom_up_segments=ci.bottom_up_segments,
        bottom_up_total=bottom_up_total,
        bottom_up_currency=bottom_up_currency,
        target_revenue=ci.target_revenue,
        target_revenue_currency=ci.target_revenue_currency,
        target_revenue_period=ci.target_revenue_period,
        research_performed=ci.research_performed,
        reviewed=reviewed,
        reviewer=ci.reviewer if reviewed else None,
        flows_to_fdd_lbo=reviewed and status != "blocked",
    )
    return case, stage, reason, open_items


__all__ = ["build_commercial_case", "build_external_query"]
