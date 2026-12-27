"""F2: reviewer-disputed finding caps conclusion + emits an open item."""

from __future__ import annotations

import copy
from typing import Any

from fany_agents.diligence import execute_diligence
from fany_agents.diligence.review import apply_finding_review
from fany_config.diligence import DiligenceResult, FindingStatus, OpenItemStatus

from tests.diligence.evaluation import synthetic_fixtures as fx


def _result_payload() -> dict[str, Any]:
    result = execute_diligence(
        request_snapshot={"workflow": "financial_dd", "context": fx.CONTEXT},
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        adjusted_financials=copy.deepcopy(fx.ADJUSTED),
        graph_slice=copy.deepcopy(fx.GRAPH),
    )
    assert result.conclusion_status.value == "supported"
    return result.model_dump(mode="json")


def _review(payload: dict[str, Any], finding_id: str, status: FindingStatus) -> Any:
    return apply_finding_review(
        payload,
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        finding_id=finding_id,
        status=status,
        reviewer="partner-1",
        reviewer_note="SYNTHETIC review note",
        note_provided=True,
    )


def test_disputed_finding_caps_conclusion_and_emits_open_item() -> None:
    payload = _result_payload()
    flag_id = payload["findings"][1]["id"]
    new_payload, _, previous, changed = _review(payload, flag_id, FindingStatus.DISPUTED)
    assert changed and previous == "proposed"
    result = DiligenceResult.model_validate(new_payload)
    assert result.conclusion_status.value == "partial"  # capped from supported
    items = [i for i in result.open_items if flag_id in i.related_finding_ids]
    assert len(items) == 1
    assert items[0].status is OpenItemStatus.OPEN
    assert "disputed" in items[0].title.lower()
    assert [ws.value for ws in items[0].blocking_workstreams] == ["financial_dd"]


def test_disputed_review_is_idempotent_without_duplicate_open_item() -> None:
    payload = _result_payload()
    flag_id = payload["findings"][1]["id"]
    once, _, _, _ = _review(payload, flag_id, FindingStatus.DISPUTED)
    twice, _, _, changed = _review(once, flag_id, FindingStatus.DISPUTED)
    assert not changed
    assert twice == once


def test_leaving_disputed_closes_item_but_never_restores_supported() -> None:
    payload = _result_payload()
    flag_id = payload["findings"][1]["id"]
    disputed, _, _, _ = _review(payload, flag_id, FindingStatus.DISPUTED)
    resolved, _, _, changed = _review(disputed, flag_id, FindingStatus.REJECTED)
    assert changed
    result = DiligenceResult.model_validate(resolved)
    # Conservative: only a rerun re-derives supported.
    assert result.conclusion_status.value == "partial"
    items = [i for i in result.open_items if flag_id in i.related_finding_ids]
    assert len(items) == 1 and items[0].status is OpenItemStatus.CLOSED


def test_accepted_and_rejected_do_not_cap_conclusion() -> None:
    payload = _result_payload()
    adj_id, flag_id = payload["findings"][0]["id"], payload["findings"][1]["id"]
    accepted, _, _, _ = _review(payload, adj_id, FindingStatus.ACCEPTED)
    result = DiligenceResult.model_validate(accepted)
    assert result.conclusion_status.value == "supported"
    assert result.open_items == []
    rejected, _, _, _ = _review(payload, flag_id, FindingStatus.REJECTED)
    result = DiligenceResult.model_validate(rejected)
    assert result.conclusion_status.value == "supported"
    assert result.open_items == []


def test_legacy_disputed_payload_is_capped_on_idempotent_resubmission() -> None:
    """Payloads disputed before F2 (supported, no open item) get remediated."""
    payload = _result_payload()
    flag = payload["findings"][1]
    flag.update(status="disputed", reviewer="partner-1", reviewer_note="SYNTHETIC review note")
    assert payload["conclusion_status"] == "supported" and payload["open_items"] == []
    new_payload, _, _, changed = _review(payload, flag["id"], FindingStatus.DISPUTED)
    assert changed
    result = DiligenceResult.model_validate(new_payload)
    assert result.conclusion_status.value == "partial"
    assert len(result.open_items) == 1
