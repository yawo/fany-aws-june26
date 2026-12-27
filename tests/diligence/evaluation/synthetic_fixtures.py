"""SYNTHETIC evaluation fixtures for DD tranche A §13 (anonymized, invented).

Every value in this module is SYNTHETIC: hand-built numbers for a fictional
target ("Project Synthetic"), preserved by workflow version so regressions
can be compared across releases. Nothing here is customer data, and results
over these fixtures are NOT evidence of real-world extraction accuracy
(plan §7). The only real-document regression is the Wirecard path
(``make demo-real`` / the synthetic Wirecard e2e suite), tracked separately.

Fixture version: ``synthetic-v1`` against workflow ``dd-0.1`` / skill
``0.1.0`` / reconciliation ``recon-v1``. Bump the fixture version (and keep
the old rubric results) when a fixture's expected outcome changes on
purpose; never silently rewrite history.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook

FIXTURE_VERSION = "synthetic-v1"
EVALUATION_DATE = "2026-12-27"

# Fixed SYNTHETIC identifiers (ULID-shaped where the contract requires it).
DEAL = "01J0DEA7000000000000000001"
RUN = "01J0R0N0000000000000000001"
DOC_STATEMENT = "01J0D0C0000000000000000001"  # synthetic annual report
DOC_SCHEDULE = "01J0D0C0000000000000000002"  # synthetic TB workbook
DOC_ENTITY_B = "01J0D0C0000000000000000003"  # synthetic second-entity workbook
LINE_ITEM = "01J0AA00000000000000000REV"
ADJUSTMENT = "01J0ADJ0000000000000000001"
FLAG = "01J0F7AG000000000000000001"

GRAPH: dict[str, Any] = {
    "nodes": [
        {"ulid": DOC_STATEMENT, "label": "SourceDocument"},
        {
            "ulid": LINE_ITEM,
            "label": "LineItem",
            "source_document_ulid": DOC_STATEMENT,
            "page": 7,
        },
    ],
    "edges": [],
}

# Hand-calculated bridge: reported EBITDA 1,000,000 + (-100,000) = 900,000.
# Price impact at the synthetic 8.0x multiple: -800,000.
ADJUSTED: dict[str, Any] = {
    "deal_id": DEAL,
    "run_id": RUN,
    "reported": {"deal_id": DEAL, "period": "FY2024", "ebitda": 1_000_000.0, "revenue": 5_000_000.0},
    "adjustments": [
        {
            "ulid": ADJUSTMENT,
            "deal_id": DEAL,
            "line_item_ulid": LINE_ITEM,
            "delta_amount": -100_000.0,
            "rationale": "SYNTHETIC one-off restructuring add-back reversal",
            "confidence": 0.9,
            "rule_id": "SYN-R-1",
            "rule_version": "2026.1",
            "agent_name": "expense",
            "source_refs": [LINE_ITEM],
            "one_off": True,
        }
    ],
    "adjusted": {"deal_id": DEAL, "period": "FY2024", "ebitda": 900_000.0, "revenue": 5_000_000.0},
    "flags": [
        {
            "ulid": FLAG,
            "deal_id": DEAL,
            "target_ulid": LINE_ITEM,
            "category": "revenue_recognition",
            "materiality": "high",
            "confidence": 0.7,
            "recommended_verification": "inspect synthetic cut-off",
            "source_refs": [LINE_ITEM],
        }
    ],
    "confidence": 0.85,
}

CONTEXT: dict[str, Any] = {
    "currency": "EUR",
    "periods": ["FY2024"],
    "deal_multiple": 8.0,
}

REF_STATEMENT: dict[str, Any] = {
    "id": "01J0REF0000000000000000001",
    "kind": "document",
    "document_id": DOC_STATEMENT,
    "page": 7,
    "label": "SYNTHETIC annual report note",
}
REF_SCHEDULE: dict[str, Any] = {
    "id": "01J0REF0000000000000000002",
    "kind": "document",
    "document_id": DOC_SCHEDULE,
    "sheet": "TB",
    "cell_range": "A3:E6",
    "label": "SYNTHETIC trial balance",
}

# ---------------------------------------------------------------- workbooks
# Balanced SYNTHETIC trial balance: debit 1500 = credit 1500.
TB_BALANCED: list[list[Any]] = [
    ["512000", "Banque", 1000, None, "detail"],
    ["411000", "Clients", 500, None, "detail"],
    ["101000", "Capital", None, 900, "detail"],
    ["401000", "Fournisseurs", None, 600, "detail"],
]
# Same TB with cash overstated by 250: debit 1750 vs credit 1500 (seeded
# tie-out exception, hand-calculated difference +250).
TB_UNBALANCED: list[list[Any]] = [
    ["512000", "Banque", 1250, None, "detail"],
    ["411000", "Clients", 500, None, "detail"],
    ["101000", "Capital", None, 900, "detail"],
    ["401000", "Fournisseurs", None, 600, "detail"],
]
# Second SYNTHETIC entity, balanced at a different scale: 300 = 300.
TB_ENTITY_B: list[list[Any]] = [
    ["512000", "Banque", 300, None, "detail"],
    ["101000", "Capital", None, 300, "detail"],
]

# SYNTHETIC seasonal monthly revenue: quiet winter, December peak.
# Hand-calculated annual total: 100*6 + 150*3 + 200*2 + 550 = 2000.
SEASONAL_MONTHS = [f"2024-{m:02d}" for m in range(1, 13)]
SEASONAL_REVENUE = [100, 100, 100, 100, 100, 100, 150, 150, 150, 200, 200, 550]
SEASONAL_ANNUAL = 2000


def _bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def synthetic_tb_bytes(
    rows: list[list[Any]], *, period: str = "2024-12", entity: str | None = None
) -> bytes:
    """SYNTHETIC .xlsx trial balance in the one supported M7 shape."""
    wb = Workbook()
    ws = wb.active
    ws.title = "TB"
    meta = ["currency=EUR", "scale=1", f"period={period}"]
    if entity:
        meta.append(f"entity={entity}")
    ws.append(meta)
    ws.append(["account_code", "account_label", "debit", "credit", "row_type"])
    for row in rows:
        ws.append(row)
    return _bytes(wb)


def synthetic_monthly_pl_bytes(
    *,
    months: list[str],
    revenue: list[float],
    annual: float | None,
) -> bytes:
    """SYNTHETIC monthly P&L sheet; ``annual`` adds a stated FY column."""
    wb = Workbook()
    ws = wb.active
    ws.title = "PL"
    ws.append(["currency=EUR", "scale=1"])
    headers: list[Any] = ["account_code", "account_label", *months]
    if annual is not None:
        headers.append("2024")
    ws.append(headers)
    row: list[Any] = ["701000", "Ventes SYNTHETIC", *revenue]
    if annual is not None:
        row.append(annual)
    ws.append(row)
    return _bytes(wb)


# ------------------------------------------------------- commercial / SPA / LBO
# Bottom-up hand calculation: 10,000 accounts x 10% x EUR 1,200 = 1,200,000,
# kept separate from the synthetic target revenue of 5,000,000.
COMMERCIAL_FULL: dict[str, Any] = {
    "code_name": "Project Synthetic",
    "target_revenue": 5_000_000.0,
    "target_revenue_currency": "EUR",
    "target_revenue_period": "FY2024",
    "plan_drivers": [
        {
            "id": "01J0DRV0000000000000000001",
            "name": "price growth",
            "metric": "revenue",
            "management_assumption": 105.0,
            "historical_actual": 100.0,
            "unit": "EURm",
            "period": "FY2025",
            "evidence_refs": [REF_STATEMENT],
        }
    ],
    "market_claims": [
        {
            "id": "01J0MKT0000000000000000001",
            "claim": "SYNTHETIC addressable market grows",
            "value": 50_000_000.0,
            "currency": "EUR",
            "geography": "France",
            "definition": "SYNTHETIC SMB software spend",
            "grade": "S2",
            "source_title": "SYNTHETIC industry report",
            "source_url": "https://example.org/synthetic-report",
            "publisher": "Example Institute",
            "published_on": "2026-01-15",
            "retrieved_on": "2026-12-20",
        }
    ],
    "customer_evidence": [
        {
            "id": "01J0C0S0000000000000000001",
            "anonymized_id": "CUST-001",
            "segment": "mid-market",
            "sample_method": "stratified by revenue band",
            "evidence_date": "2026-12-01",
            "coded_summary": "SYNTHETIC renewal intent positive",
            "supplied_by": "user",
        }
    ],
    "bottom_up_segments": [
        {
            "name": "SMB",
            "accounts": 10000,
            "penetration": 0.1,
            "annual_price": 1200,
            "currency": "EUR",
            "source_label": "SYNTHETIC management plan p.7",
        }
    ],
    "reviewed": True,
    "reviewer": "partner-1",
}

# Conflicting commercial plan: assumption +60% vs history with evidence
# (back-test variance 0.60 > 25% band -> unsupported) and a stale claim.
COMMERCIAL_CONFLICTING: dict[str, Any] = {
    **COMMERCIAL_FULL,
    "reviewed": False,
    "reviewer": None,
    "plan_drivers": [
        {
            "id": "01J0DRV0000000000000000002",
            "name": "volume growth",
            "metric": "revenue",
            "management_assumption": 160.0,
            "historical_actual": 100.0,
            "unit": "EURm",
            "period": "FY2025",
            "evidence_refs": [REF_STATEMENT],
        }
    ],
    "market_claims": [
        {
            **COMMERCIAL_FULL["market_claims"][0],
            "id": "01J0MKT0000000000000000002",
            "published_on": "2020-01-15",
            "retrieved_on": "2026-12-20",
        }
    ],
}

MODEL_SCHEDULES: list[dict[str, Any]] = [
    {
        "name": name,
        "value": value,
        "currency": "EUR",
        "period": "FY2024",
        "case": "lender",
        "source_kind": "document",
        "finding_id": f"synthetic-finding-{name}",
        "source_refs": [{**REF_SCHEDULE, "id": f"01J0REF000000000000000001{index}"}],
        "support_grade": "B",
    }
    for index, (name, value) in enumerate(
        (("net_debt", 250_000.0), ("nwc", 40_000.0), ("capex", 15_000.0)), start=1
    )
]

MODEL_FULL: dict[str, Any] = {
    "case": "lender",
    "currency": "EUR",
    "target_irr_hurdle": 0.2,
    "entry_multiple": 8.0,
    "inputs": MODEL_SCHEDULES,
}


def synthetic_accepted_finding(finding_id: str, **overrides: Any) -> dict[str, Any]:
    """One SYNTHETIC accepted FDD finding (reviewed, cited, graded)."""
    base: dict[str, Any] = {
        "id": finding_id,
        "deal_id": DEAL,
        "run_id": RUN,
        "title": f"SYNTHETIC finding {finding_id[-4:]}",
        "amount": 50_000.0,
        "currency": "EUR",
        "period": "FY2024",
        "confidence": 0.9,
        "status": "accepted",
        "price_destination": "net_debt",
        "rationale": "SYNTHETIC reviewed schedule",
        "support_grade": "B",
        "reviewer": "partner-1",
        "source_refs": [REF_SCHEDULE],
    }
    base.update(overrides)
    return base


SPA_FULL: dict[str, Any] = {
    "side": "buy_side",
    "jurisdiction": "France",
    "price_mechanism": "locked_box",
    "client_priorities": ["net debt definition", "leakage"],
    "spa_source_refs": [REF_STATEMENT],
    "accepted_findings": [
        synthetic_accepted_finding("01J0FND0000000000000000001"),
        synthetic_accepted_finding(
            "01J0FND0000000000000000002",
            title="SYNTHETIC uncertain tax exposure",
            category="tax",
            amount=None,
            amount_low=10_000.0,
            amount_high=90_000.0,
            confidence=0.5,
            price_destination="monitor",
        ),
        synthetic_accepted_finding(
            "01J0FND0000000000000000003",
            title="SYNTHETIC unknown litigation",
            category="litigation",
            amount=None,
            currency=None,
            period=None,
            price_destination="monitor",
        ),
        synthetic_accepted_finding(
            "01J0FND0000000000000000004",
            title="SYNTHETIC working capital peg",
            price_destination="working_capital",
        ),
    ],
    "positions": [
        {
            "finding_id": "01J0FND0000000000000000001",
            "seller_position": "excluded from net debt",
            "buyer_position": "debt-like item",
            "priority": "high",
        }
    ],
}

# SPA price-mechanics conflict: the same underlying adjustment feeds both a
# net-debt and an NWC issue (seeded double count).
SPA_DOUBLE_COUNT: dict[str, Any] = {
    **SPA_FULL,
    "accepted_findings": [
        synthetic_accepted_finding(
            "01J0FND0000000000000000001", related_adjustment_ulids=[ADJUSTMENT]
        ),
        synthetic_accepted_finding(
            "01J0FND0000000000000000004",
            price_destination="working_capital",
            related_adjustment_ulids=[ADJUSTMENT],
        ),
    ],
}

FULL_DD_REQUEST: dict[str, Any] = {
    "workflow": "full_dd",
    "workstreams": ["commercial_dd", "lbo_review", "spa_review"],
    "context": CONTEXT,
    "model_inputs": MODEL_FULL,
    "commercial_inputs": COMMERCIAL_FULL,
    "spa_inputs": SPA_FULL,
}
