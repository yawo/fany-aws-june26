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


def _one_page_text(ctx) -> str:
    one = PackRenderer().render(ctx).one_page_pdf
    return " ".join(
        " ".join((p.extract_text() or "").split()) for p in PdfReader(io.BytesIO(one)).pages
    )


def test_chip_shows_percentile_with_enough_corpus(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(
        af_loader,
        models_loader,
        coverage_loader,
        audit_loader,
        lambda _t, _v: {"percentile": 78.0, "n": 23, "insufficient": False},
    )
    ctx = svc.build_context(DEAL)
    assert any(r.benchmark and r.benchmark["percentile"] == 78.0 for r in ctx.adjustments)
    assert "p78 vs sector (n=23)" in _pack_text(ctx)


def test_one_pager_shows_adjustment_intensity_line(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    """AGENTS_25: the one-pager carries the adjustment-intensity line under the
    EBITDA delta (the plan's 'quietly devastating in a demo' item)."""
    svc = _service(
        af_loader,
        models_loader,
        coverage_loader,
        audit_loader,
        lambda _t, _v: {"percentile": 78.0, "n": 23, "insufficient": False},
    )
    text = _one_page_text(svc.build_context(DEAL))
    assert "Adjustment intensity vs sector" in text
    assert "p78 vs sector (n=23)" in text


def test_one_pager_intensity_line_absent_without_benchmark(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(af_loader, models_loader, coverage_loader, audit_loader, None)
    assert "Adjustment intensity vs sector" not in _one_page_text(svc.build_context(DEAL))


def test_chip_is_honest_on_small_corpus(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(
        af_loader,
        models_loader,
        coverage_loader,
        audit_loader,
        lambda _t, _v: {"percentile": None, "n": 3, "insufficient": True},
    )
    assert "insufficient corpus (n=3)" in _pack_text(svc.build_context(DEAL))


def test_no_loader_means_no_chip(af_loader, models_loader, coverage_loader, audit_loader) -> None:
    svc = _service(af_loader, models_loader, coverage_loader, audit_loader, None)
    assert all(r.benchmark is None for r in svc.build_context(DEAL).adjustments)


def test_per_request_loader_overrides_deployment_default(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    """Fable review P2 #11: a per-deal loader (bound to THIS deal's sector) wins
    over the service default, so the chip is right per deal — not one sector per
    deployment. Service built with NO default loader still chips via the override."""
    svc = _service(af_loader, models_loader, coverage_loader, audit_loader, None)
    ctx = svc.build_context(
        DEAL,
        benchmark_loader=lambda _t, _v: {"percentile": 55.0, "n": 12, "insufficient": False},
    )
    assert any(r.benchmark and r.benchmark["percentile"] == 55.0 for r in ctx.adjustments)


def test_production_factory_wires_benchmark_loader_when_configured(monkeypatch) -> None:
    # Regression: the prod factory used to construct OutputPackService without a
    # benchmark_loader, leaving the chip permanently inert. With sector/size_band
    # configured it now wires a real HttpBenchmarkLoader.
    import fany_output.api.app as appmod
    from fany_output.pack_service import HttpBenchmarkLoader

    monkeypatch.setenv("FANY_BENCHMARK_SECTOR", "payments")
    monkeypatch.setenv("FANY_BENCHMARK_SIZE_BAND", "1b+")
    svc = appmod._build_service()
    assert isinstance(svc._benchmark_loader, HttpBenchmarkLoader)

    monkeypatch.delenv("FANY_BENCHMARK_SECTOR")
    svc2 = appmod._build_service()
    assert svc2._benchmark_loader is None  # gracefully disabled without config
