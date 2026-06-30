"""Runners that fetch adjusted financials for a deal + drive the models (AGENTS_07).

The HTTP API delegates here so the same runner path serves manual triggers and
the future scheduler. ``AdjustedFinancials`` is the AGENTS_05/06 contract; when
a live agents service is unreachable, the runner falls back to an injected
loader so tests stay hermetic.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Protocol, runtime_checkable

from fany_config import AdjustedFinancials

from fany_models.assumptions import AuditBus, NullAuditBus
from fany_models.dcf import DCFModel, DCFResult
from fany_models.lbo import LBOModel, LBOResult

log = logging.getLogger("fany_models.runners")


@runtime_checkable
class AdjustedFinancialsLoader(Protocol):
    def load(self, deal_id: str) -> AdjustedFinancials: ...


class HttpAdjustedFinancialsLoader:
    """Fetch the latest completed AdjustedFinancials for a deal from AGENTS_05.

    Hits ``GET /agents/runs?deal_id=...`` (the agents harness). Failures
    degrade to a ``ValueError`` so the API returns a clear 502 rather than
    silently modelling empty financials (PRD: "do not build the DCF before the
    adjusted financials engine works").
    """

    def __init__(self, base_url: str | None = None, *, timeout: float = 10.0) -> None:
        self._base_url = base_url or os.environ.get("AGENTS_BASE_URL", "http://agents:8085")
        self._timeout = timeout

    def load(self, deal_id: str) -> AdjustedFinancials:
        url = f"{self._base_url}/agents/runs?deal_id={deal_id}"
        try:
            with urllib.request.urlopen(url, timeout=self._timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise ValueError(f"could not load adjusted financials for {deal_id}: {exc}") from exc
        af = data.get("adjusted_financials") if isinstance(data, dict) else None
        if not isinstance(af, dict):
            raise ValueError(f"no adjusted financials returned for {deal_id}")
        return AdjustedFinancials.model_validate(af)


class ModelsRunner:
    """Drives DCF + LBO for a deal, emitting assumption audit events."""

    def __init__(
        self,
        *,
        dcf: DCFModel | None = None,
        lbo: LBOModel | None = None,
        loader: AdjustedFinancialsLoader | None = None,
        audit_bus: AuditBus | None = None,
    ) -> None:
        self.dcf = dcf or DCFModel()
        self.lbo = lbo or LBOModel()
        self.loader = loader or HttpAdjustedFinancialsLoader()
        self.audit_bus: AuditBus = audit_bus or NullAuditBus()

    def load_adjusted_financials(self, deal_id: str) -> AdjustedFinancials:
        return self.loader.load(deal_id)

    def run_dcf(
        self,
        deal_id: str,
        *,
        run_id: str,
        af: AdjustedFinancials | None = None,
        country: str | None = None,
        region: str | None = None,
        sector: str | None = None,
    ) -> DCFResult:
        af = af or self.load_adjusted_financials(deal_id)
        # ponytail: override DCF model params only when caller provides them
        dcf = self.dcf
        if country or region or sector:
            dcf = DCFModel(
                loader=dcf.loader,
                horizon=dcf.horizon,
                growth=dcf.growth,
                terminal_growth=dcf.terminal_growth,
                cost_of_debt=dcf.cost_of_debt,
                debt_weight=dcf.debt_weight,
                country=country or dcf.country,
                region=region or dcf.region,
                sector=sector or dcf.sector,
            )
        return dcf.run(af, run_id=run_id, audit_bus=self.audit_bus)

    def run_lbo(
        self, deal_id: str, *, run_id: str, af: AdjustedFinancials | None = None
    ) -> LBOResult:
        af = af or self.load_adjusted_financials(deal_id)
        return self.lbo.run(af, run_id=run_id, audit_bus=self.audit_bus)


__all__ = ["AdjustedFinancialsLoader", "HttpAdjustedFinancialsLoader", "ModelsRunner"]
