"""Shared fixtures for AGENTS_07 financial-model tests.

Hermetic: no network (Damodaran loader falls back to committed fixtures), no
live agents service (AdjustedFinancialsLoader is a stub). Every test points
the loader at an isolated tmp datasets root so refresh/snapshot tests do not
collide with the repo's committed fixture cache.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fany_config import AdjustedFinancials, ReportedFinancials
from fany_models.assumptions import CapturingAuditBus
from fany_models.damodaran_loader import DamodaranLoader
from fany_models.dcf import DCFModel
from fany_models.lbo import LBOModel
from fany_models.runners import ModelsRunner

REPO_FIXTURES = Path(__file__).resolve().parents[2] / "data" / "datasets" / "damodaran" / "fixtures"


def _line(ulid: str, canonical: str, value: float) -> dict[str, Any]:
    return {"ulid": ulid, "canonical_ifrs": canonical, "value": value}


@pytest.fixture
def adjusted_financials() -> AdjustedFinancials:
    items = [
        _line("01J0LI0000000000000000RV", "Revenue", 10_000_000.0),
        _line("01J0LI000000000000000EB", "OperatingProfitEBIT", 2_000_000.0),
        _line("01J0LI000000000000000DA", "DepreciationAndAmortisation", 500_000.0),
        _line("01J0LI000000000000000CX", "CapitalExpenditure", 600_000.0),
    ]
    return AdjustedFinancials(
        deal_id="01J0DEAL000000000000000001",
        run_id="01J0RUN0000000000000000001",
        reported=ReportedFinancials(
            deal_id="01J0DEAL000000000000000001",
            ebitda=2_000_000.0,
            revenue=10_000_000.0,
            line_items=items,
        ),
        adjusted=ReportedFinancials(
            deal_id="01J0DEAL000000000000000001",
            ebitda=2_000_000.0,
            revenue=10_000_000.0,
            line_items=items,
        ),
        confidence=0.85,
    )


class StubAdjustedFinancialsLoader:
    def __init__(self, af: AdjustedFinancials) -> None:
        self._af = af

    def load(self, deal_id: str) -> AdjustedFinancials:
        return self._af


@pytest.fixture
def datasets_root(tmp_path: Path) -> Path:
    """An isolated datasets root with the committed fixtures copied in."""
    root = tmp_path / "damodaran"
    fixtures = root / "fixtures"
    fixtures.mkdir(parents=True)
    for name in ("risk_free_rates.csv", "equity_risk_premiums.csv", "betas.csv"):
        (fixtures / name).write_bytes((REPO_FIXTURES / name).read_bytes())
    return root


@pytest.fixture
def loader(datasets_root: Path) -> DamodaranLoader:
    return DamodaranLoader(datasets_root=datasets_root, fixture_fallback=True)


@pytest.fixture
def dcf_model(loader: DamodaranLoader) -> DCFModel:
    return DCFModel(loader=loader, country="Germany", region="Europe", sector="Financials")


@pytest.fixture
def lbo_model() -> LBOModel:
    return LBOModel(entry_multiple=8.0, debt_pct=0.5, debt_rate=0.06, sweep=0.5, growth=0.03)


@pytest.fixture
def audit_bus() -> CapturingAuditBus:
    return CapturingAuditBus()


@pytest.fixture
def models_runner(
    dcf_model: DCFModel,
    lbo_model: LBOModel,
    adjusted_financials: AdjustedFinancials,
    audit_bus: CapturingAuditBus,
) -> ModelsRunner:
    return ModelsRunner(
        dcf=dcf_model,
        lbo=lbo_model,
        loader=StubAdjustedFinancialsLoader(adjusted_financials),
        audit_bus=audit_bus,
    )
