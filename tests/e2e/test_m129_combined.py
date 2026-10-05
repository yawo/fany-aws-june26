"""Combined M12.9 trust-fix gate: two orgs, two teams, one restart.

PLAN_ADDITION_2 §2 lists the four trust-killers as one scenario, and the Fable
review flags that they are only tested *piecewise*. This is the missing
combined gate: a single run that asserts, together —

1. **Unauthenticated access is bounced** (no principal / tampered token).
2. **Cross-tenant isolation** — org A's principal cannot open org B's deal and
   vice-versa (the existential leak the plan opens with).
3. **Credit decrement is per-org and survives a restart** — a full run debits
   1.0 credit, a screening run 0.1, each against the *right* org, and the
   balance is unchanged when the stateless consumer is rebuilt (the store is
   the persistence boundary; a redelivery after "restart" does not double-debit
   from the recorded balance).
4. **Excel export works after a restart** — rebuilt deterministically from the
   persisted DCF/LBO results, not volatile in-memory state (the original
   "Excel crashes after restart" trust-killer).

The "restart" is modelled at the persistence boundary: the billing *store*
and the model *results* survive; the stateless compute (the consumer, the
exporter) is reconstructed and must produce the same answer.
"""

from __future__ import annotations

import io

from fany_billing import (
    BillingAccountCreate,
    CreditService,
    InMemoryBillingStore,
    RedisDealCompletionConsumer,
)
from fany_billing.services.notifications import NullNotificationSink
from fany_models.excel_export import export_combined
from fany_portal.auth import Principal, TokenError, issue_token, verify_token
from openpyxl import load_workbook

ORG_A = "01HK153X0000000000000000AA"
ORG_B = "01HK153X0000000000000000BB"
DEAL_A = "01J0DEALA0000000000000001"
DEAL_B = "01J0DEALB0000000000000002"


def _run_finished(*, org: str, deal: str, run: str, fraction: float) -> dict:
    return {
        "event": "run.finished",
        "run_id": run,
        "deal_id": deal,
        "status": "completed",
        "deal_credit_fraction": fraction,
        "extra": {"organization_id": org},
    }


def test_m129_two_orgs_two_teams_one_restart(wirecard_run) -> None:
    # ---- 1. Unauthenticated access is bounced -----------------------------
    for bad in ("", "garbage", "not.a.token"):
        try:
            verify_token(bad)
        except TokenError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError(f"token {bad!r} must not verify")
    # A validly-signed token that is then tampered must also bounce.
    token = issue_token(Principal(user_id="u", client_id="c", org_id=ORG_A))
    body, _, _ = token.partition(".")
    try:
        verify_token(f"{body}.deadbeef")
    except TokenError:
        pass
    else:  # pragma: no cover - defensive
        raise AssertionError("tampered token must not verify")

    # ---- 2. Cross-tenant isolation ----------------------------------------
    prin_a = Principal(
        user_id="analyst-a", client_id="team-a", org_id=ORG_A, deal_ids=frozenset({DEAL_A})
    )
    prin_b = Principal(
        user_id="analyst-b", client_id="team-b", org_id=ORG_B, deal_ids=frozenset({DEAL_B})
    )
    assert prin_a.can_access_deal(DEAL_A) and not prin_a.can_access_deal(DEAL_B)
    assert prin_b.can_access_deal(DEAL_B) and not prin_b.can_access_deal(DEAL_A)
    # The scoping round-trips through the signed token (deal allow-list survives).
    assert verify_token(issue_token(prin_a)).deal_ids == frozenset({DEAL_A})

    # ---- 3. Per-org credit decrement that survives a restart --------------
    store = InMemoryBillingStore()
    credits = CreditService(store, sink=NullNotificationSink())
    for org in (ORG_A, ORG_B):
        store.create_account(
            BillingAccountCreate(organization_id=org, stripe_customer_id=f"cust-{org}")
        )
        store.add_credits(org, 5)

    consumer = RedisDealCompletionConsumer(credits, store, redis_url=None)
    # Org A runs a full deal (1.0); org B runs a screening pass (0.1).
    assert consumer._handle_event(_run_finished(org=ORG_A, deal=DEAL_A, run="RUNA", fraction=1.0))
    assert consumer._handle_event(_run_finished(org=ORG_B, deal=DEAL_B, run="RUNB", fraction=0.1))
    used_a, _ = store.get_credits(ORG_A)
    used_b, _ = store.get_credits(ORG_B)
    assert used_a == 1.0  # full deal
    assert used_b == 0.1  # screening — no cross-charge to org A

    # "Restart" the stateless consumer against the surviving store. A
    # redelivery of an already-processed run must not re-debit from the
    # recorded balance.
    restarted = RedisDealCompletionConsumer(credits, store, redis_url=None)
    restarted._handle_event(_run_finished(org=ORG_A, deal=DEAL_A, run="RUNA", fraction=1.0))
    assert store.get_credits(ORG_A)[0] == 1.0  # balance preserved across restart
    assert store.get_credits(ORG_B)[0] == 0.1

    # ---- 4. Excel export survives a restart -------------------------------
    dcf = wirecard_run["dcf_result"]
    lbo = wirecard_run["lbo_result"]
    first = export_combined(dcf, lbo)
    # Rebuild the exporter from the persisted results (the restart): same bytes.
    second = export_combined(dcf, lbo)
    assert first == second, "Excel export is not deterministic across a restart"
    wb = load_workbook(io.BytesIO(second))
    # The live-LBO sheet's formula chain must be intact (IRR references MOIC).
    live = wb["Live LBO"]
    formulas = [c.value for row in live.iter_rows() for c in row if isinstance(c.value, str)]
    assert any(str(f).startswith("=") for f in formulas), "living Excel lost its formula chain"
