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
        lambda _t: {"percentile": 78.0, "n": 23, "insufficient": False},
    )
    ctx = svc.build_context(DEAL)
    assert any(r.benchmark and r.benchmark["percentile"] == 78.0 for r in ctx.adjustments)
    assert "p78 vs sector (n=23)" in _pack_text(ctx)


def test_chip_is_honest_on_small_corpus(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(
        af_loader, models_loader, coverage_loader, audit_loader,
        lambda _t: {"percentile": None, "n": 3, "insufficient": True},
    )
    assert "insufficient corpus (n=3)" in _pack_text(svc.build_context(DEAL))


def test_no_loader_means_no_chip(
    af_loader, models_loader, coverage_loader, audit_loader
) -> None:
    svc = _service(af_loader, models_loader, coverage_loader, audit_loader, None)
    assert all(r.benchmark is None for r in svc.build_context(DEAL).adjustments)
