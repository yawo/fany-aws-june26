"""fany-models: DCF + LBO from adjusted financials, Damodaran loader, Excel export.

Owns the Layer 5 financial models (AGENTS_07). DCF and LBO are populated
automatically from AGENTS_06 adjusted financials with documented assumptions,
three scenarios (base/upside/downside), WACC from a versioned Damodaran
snapshot, Excel export, and a monthly arq-scheduled Damodaran refresh job.

Public surface:
    DCFModel / DCFResult        — free cash-flow projection + WACC + terminal value.
    LBOModel / LBOResult        — sources & uses, debt schedule, IRR/MOIC.
    DamodaranLoader / Snapshot  — versioned public-dataset cache for WACC inputs.
    excel_export                — Assumptions/DCF/LBO/Scenarios workbook.
    ModelsRunner                — fetches adjusted financials + drives both models.
    create_app                  — FastAPI app (POST /models/dcf, /models/lbo, GET excel).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI


from fany_models.assumptions import (
    Assumption,
    AssumptionsLog,
    AuditBus,
    CapturingAuditBus,
    NullAuditBus,
    Scenario,
    ScenarioName,
    emit_assumptions,
)
from fany_models.damodaran_loader import (
    DamodaranLoader,
    DamodaranSnapshot,
    WaccComponents,
    default_datasets_root,
)
from fany_models.damodaran_refresh import arq_cron_jobs, parse_cron, refresh_datasets
from fany_models.dcf import DCFModel, DCFResult, DCFScenarioResult, FCFFYear
from fany_models.excel_export import export_combined, export_dcf, export_lbo
from fany_models.lbo import (
    DebtYear,
    LBOModel,
    LBOResult,
    LBOScenarioResult,
    SourcesUsesRow,
)
from fany_models.runners import HttpAdjustedFinancialsLoader, ModelsRunner

__all__ = [
    "Assumption",
    "AssumptionsLog",
    "AuditBus",
    "CapturingAuditBus",
    "DCFModel",
    "DCFResult",
    "DCFScenarioResult",
    "DamodaranLoader",
    "DamodaranSnapshot",
    "DebtYear",
    "FCFFYear",
    "HttpAdjustedFinancialsLoader",
    "LBOModel",
    "LBOResult",
    "LBOScenarioResult",
    "ModelsRunner",
    "NullAuditBus",
    "Scenario",
    "ScenarioName",
    "SourcesUsesRow",
    "WaccComponents",
    "arq_cron_jobs",
    "create_app",
    "default_datasets_root",
    "emit_assumptions",
    "export_combined",
    "export_dcf",
    "export_lbo",
    "parse_cron",
    "refresh_datasets",
]


def create_app() -> FastAPI:
    """Construct the models FastAPI app (lazy import to keep package import cheap)."""
    from fany_models.api import create_app as _create_app

    return _create_app()
