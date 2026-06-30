"""Damodaran loader: ingests a tiny fixture dataset -> WACC components (AGENTS_07)."""

from __future__ import annotations

import pytest
from fany_models.damodaran_loader import DamodaranLoader


def test_loader_ingests_fixture_to_wacc_components(loader: DamodaranLoader) -> None:
    snap = loader.load_snapshot()
    assert snap.version.startswith("v")
    assert snap.is_complete()
    comp = loader.wacc_components(snap, country="Germany", region="Europe", sector="Technology")
    assert comp.risk_free_rate == pytest.approx(0.025)
    assert comp.equity_risk_premium == pytest.approx(0.055)
    assert comp.beta == pytest.approx(1.28)
    assert comp.snapshot_version == snap.version


def test_loader_falls_back_to_first_row_when_country_missing(loader: DamodaranLoader) -> None:
    snap = loader.load_snapshot()
    # A country not in the fixture still resolves via the first-row fallback.
    comp = loader.wacc_components(snap, country="Atlantis", region="Europe", sector="Financials")
    assert comp.risk_free_rate > 0
    assert comp.equity_risk_premium > 0


def test_load_snapshot_never_hits_network(loader: DamodaranLoader) -> None:
    # Point URLs at an unreachable host; load_snapshot must still succeed.
    loader.risk_free_url = "http://127.0.0.1:1/rf.xls"
    loader.erp_url = "http://127.0.0.1:1/erp.xls"
    loader.betas_url = "http://127.0.0.1:1/betas.xls"
    snap = loader.load_snapshot()
    assert snap.is_complete()
    comp = loader.wacc_components(snap, country="Germany", region="Europe", sector="Financials")
    assert comp.cost_of_equity > 0


def test_manifest_records_checksums(loader: DamodaranLoader) -> None:
    snap = loader.load_snapshot()
    for name in ("risk_free_rates.csv", "equity_risk_premiums.csv", "betas.csv"):
        assert snap.checksum(name)


def test_committed_snapshot_manifest_is_loadable(loader: DamodaranLoader) -> None:
    """FULL_REVIEW_1 F1: a release tag must ship a real (non-fixture) snapshot.

    The repo's committed snapshot (``data/datasets/damodaran/v*/``) is the
    WACC baseline the demo + production model runs cite. Its manifest must be
    loadable + report ``used_fixtures`` so a CI check can fail a release tag
    when the snapshot is fixture-scale (``used_fixtures=true``) instead of the
    real Damodaran numbers. This test asserts the manifest is well-formed; the
    release-gate CI check (``make e2e-infra`` / ``.github/workflows/ci.yml``)
    asserts ``used_fixtures`` is ``false`` before a tag is cut.
    """
    snap = loader.load_snapshot()
    manifest = snap.manifest
    assert "version" in manifest
    assert "files" in manifest
    assert "used_fixtures" in manifest
    # The manifest records per-file checksums so assumptions cite a frozen snapshot.
    for name in ("risk_free_rates.csv", "equity_risk_premiums.csv", "betas.csv"):
        assert manifest["files"][name]["sha256"]
        assert manifest["files"][name]["bytes"] > 0
