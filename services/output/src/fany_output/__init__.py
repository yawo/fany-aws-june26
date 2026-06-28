"""fany-output: one-page + analysis pack PDFs, EBITDA bridge, audit ref (AGENTS_09).

Owns the PRD Layer 1 (one-page deal signal) + Layer 2 (analysis pack) output
artifacts rendered as investment-grade PDFs, plus the embeddable sensitivity
simulator spec consumed by the AGENTS_10 portal. Model computation stays in
AGENTS_07; the audit trail JSON stays in AGENTS_08; this service renders.

Public surface:
    OutputContext / OutputBundle         — inputs + the rendered pack contract.
    EBITDABridge / BridgeStep            — reported -> adjusted EBITDA waterfall.
    DealSignal / RedFlagRow / AdjustmentRow — one-page + analysis-pack rows.
    SensitivitySimulatorSpec             — embeddable spec for AGENTS_10.
    PackRenderer                         — renders the one-page + analysis pack.
    OutputPackService                    — assembles a deal's bundle from inputs.
    create_app                           — FastAPI app (POST /output/pack).
"""

from __future__ import annotations

from fany_output.contracts import (
    TEMPLATE_VERSION,
    AdjustmentRow,
    CoverageMap,
    DealSignal,
    EBITDABridge,
    OutputBundle,
    OutputContext,
    RedFlagRow,
    SensitivitySimulatorSpec,
    materiality_rank,
    qoe_rating,
    signal_for,
)
from fany_output.pack_service import NullPackStore, OutputPackService, PackStore
from fany_output.render import PackRenderer

__all__ = [
    "AdjustmentRow",
    "CoverageMap",
    "DealSignal",
    "EBITDABridge",
    "NullPackStore",
    "OutputBundle",
    "OutputContext",
    "OutputPackService",
    "PackRenderer",
    "PackStore",
    "RedFlagRow",
    "SensitivitySimulatorSpec",
    "TEMPLATE_VERSION",
    "create_app",
    "materiality_rank",
    "qoe_rating",
    "signal_for",
]


def create_app():  # type: ignore[no-untyped-def]
    """Construct the output FastAPI app (lazy import to keep package import cheap)."""
    from fany_output.api import create_app as _create_app

    return _create_app()
