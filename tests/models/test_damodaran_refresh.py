"""Damodaran refresh job: versioned snapshot + checksum delta + retry + audit (AGENTS_07)."""

from __future__ import annotations

import pytest
from fany_models.assumptions import CapturingAuditBus
from fany_models.damodaran_loader import DamodaranLoader
from fany_models.damodaran_refresh import arq_cron_jobs, parse_cron, refresh_datasets


def test_refresh_creates_versioned_snapshot(loader: DamodaranLoader) -> None:
    summary = refresh_datasets(loader, audit_bus=CapturingAuditBus())
    assert summary["version"].startswith("v")
    assert summary["changed"] is True
    snap = loader.latest_snapshot()
    assert snap is not None
    assert snap.is_complete()


def test_refresh_detects_checksum_change(loader: DamodaranLoader) -> None:
    bus = CapturingAuditBus()
    first = refresh_datasets(loader, audit_bus=bus)
    assert first["changed"] is True
    # Second refresh with unchanged fixtures -> not changed (reuses snapshot).
    second = refresh_datasets(loader, audit_bus=bus)
    assert second["changed"] is False
    assert second["version"] == first["version"]


def test_refresh_writes_audit_event(loader: DamodaranLoader) -> None:
    bus = CapturingAuditBus()
    refresh_datasets(loader, audit_bus=bus)
    events = [e for e in bus.events if e["event"] == "damodaran.refresh"]
    assert events
    assert "version" in events[0]
    assert "changed" in events[0]
    assert events[0]["actor"] == "fany-models:damodaran_refresh"


def test_refresh_retries_on_transient_failure_then_uses_fixture(datasets_root, tmp_path) -> None:
    # Point all URLs at an unreachable host; fixture fallback keeps the job alive.
    loader = DamodaranLoader(
        datasets_root=datasets_root,
        risk_free_url="http://127.0.0.1:1/rf.xls",
        erp_url="http://127.0.0.1:1/erp.xls",
        betas_url="http://127.0.0.1:1/betas.xls",
        timeout=0.5,
        fixture_fallback=True,
    )
    summary = refresh_datasets(loader, audit_bus=CapturingAuditBus())
    assert summary["used_fixtures"] is True
    assert summary["version"].startswith("v")


def test_parse_cron_validates_at_boot() -> None:
    # Default monthly cron parses.
    minute, hours, days, months, dows = parse_cron("0 0 1 * *")
    assert minute == 0
    assert days == {1}
    assert months == set(range(1, 13))
    with pytest.raises(ValueError):
        parse_cron("not a cron")
    with pytest.raises(ValueError):
        parse_cron("0 0 99 * *")  # day out of range


def test_arq_cron_jobs_uses_env(monkeypatch) -> None:
    monkeypatch.setenv("DAMODARAN_REFRESH_CRON", "0 0 1 * *")
    jobs = arq_cron_jobs()
    assert jobs
