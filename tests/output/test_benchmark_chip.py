"""test_benchmark_chip: adjustment rows carry a benchmark chip (AGENTS_25)."""

from __future__ import annotations

import io

from fany_output.pack_service import OutputPackService
from fany_output.render import PackRenderer
from pypdf import PdfReader

from tests.output.conftest import DEAL


def _service(af_loader, models_loader, coverage_loader, audit_loader, benchmark_loader):
    return OutputPackService(
        af_loader=af_loader,
        models_loader=models_loader,
        coverage_loader=coverage_loader,
        audit_loader=audit_loader,
        benchmark_loader=benchmark_loader,
    )


def _pack_text(ctx) -> str:
    pack = PackRenderer().render(ctx).analysis_pack_pdf
    return " ".join(
        " ".join((p.extract_text() or "").split()) for p in PdfReader(io.BytesIO(pack)).pages
    )


def test_chip_shows_percentile_with_enough_corpus(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(
        af_loader, models_loader, coverage_loader, audit_loader,
        lambda _t, _v: {"percentile": 78.0, "n": 23, "insufficient": False},
    )
    ctx = svc.build_context(DEAL)
    assert any(r.benchmark and r.benchmark["percentile"] == 78.0 for r in ctx.adjustments)
    assert "p78 vs sector (n=23)" in _pack_text(ctx)


def test_chip_is_honest_on_small_corpus(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(
        af_loader, models_loader, coverage_loader, audit_loader,
        lambda _t, _v: {"percentile": None, "n": 3, "insufficient": True},
    )
    assert "insufficient corpus (n=3)" in _pack_text(svc.build_context(DEAL))


def test_no_loader_means_no_chip(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(af_loader, models_loader, coverage_loader, audit_loader, None)
    assert all(r.benchmark is None for r in svc.build_context(DEAL).adjustments)


def test_production_factory_wires_benchmark_loader_when_configured(monkeypatch) -> None:
    # Regression: the prod factory used to construct OutputPackService without a
    # benchmark_loader, leaving the chip permanently inert. With sector/size_band
    # configured it now wires a real HttpBenchmarkLoader.
    from fany_output.pack_service import HttpBenchmarkLoader

    import fany_output.api.app as appmod

    monkeypatch.setenv("FANY_BENCHMARK_SECTOR", "payments")
    monkeypatch.setenv("FANY_BENCHMARK_SIZE_BAND", "1b+")
    svc = appmod._build_service()
    assert isinstance(svc._benchmark_loader, HttpBenchmarkLoader)

    monkeypatch.delenv("FANY_BENCHMARK_SECTOR")
    svc2 = appmod._build_service()
    assert svc2._benchmark_loader is None  # gracefully disabled without config
