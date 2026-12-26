"""Output pack assembly service (AGENTS_09).

:class:`OutputPackService` takes the four upstream inputs the output layer
depends on — adjusted financials (AGENTS_06), DCF + LBO results (AGENTS_07),
the data-room coverage map (AGENTS_01), and the signed audit export
(AGENTS_08) — and assembles an :class:`OutputContext` that the
:class:`PackRenderer` turns into the one-page + analysis-pack PDFs.

Hermetic by default: every upstream is injectable as a protocol so tests pass
in-memory fixtures. In production the HTTP loaders fetch from the live
services; the API (``api/app.py``) wires the default HTTP loaders and a
``PackStore`` that serves the rendered PDFs back over signed URLs.

The service never computes financials or model outputs; it only *assembles*
what the upstream contracts already produced, then renders. This keeps the
PRD boundary ("Model computation (AGENTS_07)" is out of scope for AGENTS_09)
honest.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from fany_config import AdjustedFinancials, AdjustmentLine, FlagLine

from fany_output.contracts import (
    TEMPLATE_VERSION,
    AdjustmentRow,
    AuditRef,
    BridgeStep,
    Citation,
    CoverageMap,
    DealSignal,
    EBITDABridge,
    ModelScenarioRow,
    ModelSection,
    OutputContext,
    RedFlagRow,
    SensitivityKnob,
    SensitivitySimulatorSpec,
    SourceRef,
    ValuationRange,
    confidence_band,
    materiality_rank,
    qoe_rating,
    signal_for,
)

log = logging.getLogger("fany_output.pack_service")


def _now() -> str:
    return datetime.now(UTC).isoformat()


#: Materiality threshold for the reported/adjusted EBITDA delta flag (PRD:
#: "materiality threshold configurable per deal (env/default)").
DEFAULT_MATERIALITY_THRESHOLD: float = float(os.environ.get("FANY_MATERIALITY_THRESHOLD", "0.05"))


#: REVIEW_OPUS_OCT H4: the DCF/LBO range is withheld from the deal signal
#: until the adjusted-financials engine is validated on real filings. Set
#: FANY_SIGNAL_VALUATION=1 to show it.
SIGNAL_VALUATION_DEFAULT: bool = os.environ.get("FANY_SIGNAL_VALUATION", "0") == "1"


def _line_value_for(af: AdjustedFinancials, line_item_ulid: str) -> float | None:
    """Return the adjusted (then reported) value for a line-item ULID."""
    for li in af.adjusted.line_items:
        if li.get("ulid") == line_item_ulid:
            v = li.get("value")
            if isinstance(v, int | float):
                return float(v)
    for li in af.reported.line_items:
        if li.get("ulid") == line_item_ulid:
            v = li.get("value")
            if isinstance(v, int | float):
                return float(v)
    return None


def _line_label(line_item_ulid: str, af: AdjustedFinancials) -> str:
    """Resolve a line-item ULID to a human label via the adjusted line items."""
    for li in af.adjusted.line_items:
        if li.get("ulid") == line_item_ulid:
            return str(li.get("canonical_ifrs") or li.get("reported_label") or line_item_ulid)
    for li in af.reported.line_items:
        if li.get("ulid") == line_item_ulid:
            return str(li.get("canonical_ifrs") or li.get("reported_label") or line_item_ulid)
    return line_item_ulid


def _delta_pct(reported: float | None, adjusted: float | None) -> float | None:
    if reported is None or adjusted is None or abs(reported) < 1e-9:
        return None
    return (adjusted - reported) / abs(reported)


@runtime_checkable
class AdjustedFinancialsLoader(Protocol):
    def load(self, deal_id: str) -> AdjustedFinancials: ...


@runtime_checkable
class ModelResultsLoader(Protocol):
    """Fetches the latest DCF + LBO results for a deal (AGENTS_07)."""

    def load_dcf(self, deal_id: str) -> dict[str, Any] | None: ...

    def load_lbo(self, deal_id: str) -> dict[str, Any] | None: ...


@runtime_checkable
class CoverageLoader(Protocol):
    def load(self, deal_id: str) -> dict[str, Any]: ...


@runtime_checkable
class AuditExportLoader(Protocol):
    def load(self, deal_id: str) -> dict[str, Any]: ...


@runtime_checkable
class EvidenceLoader(Protocol):
    def load(self, entity_id: str) -> list[SourceRef]: ...


@runtime_checkable
class DiligenceLoader(Protocol):
    """Latest persisted diligence result for a deal/run (DD M8).

    Returns the ``DiligenceResult`` dict, or ``None`` for a legacy run with
    no diligence object (report then renders unchanged).
    """

    def load(self, deal_id: str, run_id: str | None = None) -> dict[str, Any] | None: ...


class HttpAdjustedFinancialsLoader:
    """Fetch the latest completed AdjustedFinancials for a deal from AGENTS_05."""

    def __init__(self, base_url: str | None = None, *, timeout: float = 10.0) -> None:
        self._base_url = base_url or os.environ.get("AGENTS_BASE_URL", "http://agents:8085")
        self._timeout = timeout

    def load(self, deal_id: str) -> AdjustedFinancials:
        url = f"{self._base_url}/agents/runs?deal_id={deal_id}"
        data = _http_get_json(url, timeout=self._timeout)
        runs = data.get("runs") if isinstance(data, dict) else None
        if not isinstance(runs, list) or not runs:
            raise ValueError(f"no agent run returned for {deal_id}")
        latest = runs[0]
        af = latest.get("adjusted_financials") if isinstance(latest, dict) else None
        if not isinstance(af, dict):
            raise ValueError(f"no adjusted financials returned for {deal_id}")
        return AdjustedFinancials.model_validate(af)


class HttpModelResultsLoader:
    """Fetch the latest DCF + LBO runs for a deal from AGENTS_07.

    AGENTS_07 exposes ``POST /models/dcf`` + ``POST /models/lbo`` (creating a
    run) and serves Excel via ``GET /models/{run_id}/excel``. The output layer
    must not recompute the model; it asks AGENTS_07 to run it (idempotent for a
    given adjusted-financials snapshot) and reads the result back. When a run
    is already cached upstream the call is cheap.
    """

    def __init__(self, base_url: str | None = None, *, timeout: float = 30.0) -> None:
        self._base_url = base_url or os.environ.get("MODELS_BASE_URL", "http://models:8086")
        self._timeout = timeout

    def load_dcf(self, deal_id: str) -> dict[str, Any] | None:
        return _http_post_json(
            f"{self._base_url}/models/dcf?deal_id={deal_id}",
            body={},
            timeout=self._timeout,
        )

    def load_lbo(self, deal_id: str) -> dict[str, Any] | None:
        return _http_post_json(
            f"{self._base_url}/models/lbo?deal_id={deal_id}",
            body={},
            timeout=self._timeout,
        )


class HttpCoverageLoader:
    """Fetch ``GET /documents/{deal_id}/coverage`` from AGENTS_01."""

    def __init__(self, base_url: str | None = None, *, timeout: float = 10.0) -> None:
        self._base_url = base_url or os.environ.get("INGESTION_BASE_URL", "http://ingestion:8081")
        self._timeout = timeout

    def load(self, deal_id: str) -> dict[str, Any]:
        url = f"{self._base_url}/documents/{deal_id}/coverage"
        return _http_get_json(url, timeout=self._timeout)


class HttpAuditExportLoader:
    """Fetch the signed audit export for a deal from AGENTS_08.

    Hits ``POST /audit/export?deal_id=...`` (returns the metadata + a
    ``download_url``) then ``GET /audit/export/{deal_id}/download`` for the
    signed JSON body.
    """

    def __init__(self, base_url: str | None = None, *, timeout: float = 10.0) -> None:
        self._base_url = base_url or os.environ.get("AUDIT_BASE_URL", "http://audit:8087")
        self._timeout = timeout

    def load(self, deal_id: str) -> dict[str, Any]:
        meta = _http_post_json(
            f"{self._base_url}/audit/export?deal_id={deal_id}",
            body=None,
            timeout=self._timeout,
        )
        download_url = meta.get("download_url") if isinstance(meta, dict) else None
        if not download_url:
            # The audit service may serve the body inline; fall back to meta.
            return dict(meta) if isinstance(meta, dict) else {}
        body = _http_get_json(f"{self._base_url}{download_url}", timeout=self._timeout)
        if not isinstance(body, dict):
            return {}
        body.setdefault("signature", meta.get("signature") if isinstance(meta, dict) else None)
        body.setdefault("exported_at", meta.get("exported_at") if isinstance(meta, dict) else None)
        return body


class HttpEvidenceLoader:
    """Fetch page-aware source refs from AGENTS_20 ``GET /evidence/{id}``."""

    def __init__(self, base_url: str | None = None, *, timeout: float = 10.0) -> None:
        self._base_url = base_url or os.environ.get("AUDIT_BASE_URL", "http://audit:8087")
        self._timeout = timeout

    def load(self, entity_id: str) -> list[SourceRef]:
        from urllib.parse import quote

        data = _http_get_json(
            f"{self._base_url}/evidence/{quote(entity_id)}", timeout=self._timeout
        )
        refs = data.get("source_refs")
        if not isinstance(refs, list):
            return []
        parsed: list[SourceRef] = []
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            document_id = ref.get("document_id")
            if not isinstance(document_id, str) or not document_id:
                continue
            page = ref.get("page")
            parsed.append(
                SourceRef(
                    document_id=document_id,
                    page=page if isinstance(page, int) else None,
                    quote=ref.get("quote") if isinstance(ref.get("quote"), str) else None,
                )
            )
        return parsed


class HttpBenchmarkLoader:
    """Fetch an adjustment's benchmark position from the rules service (AGENTS_25).

    Bound to a deal's anonymised ``sector``/``size_band`` (never a name), it asks
    ``GET /benchmarks/adjustment/{type}/position?sector=&size_band=&value=`` and
    returns ``{percentile, n, insufficient, ...}`` for the pack's benchmark chip.
    Callable as ``loader(adjustment_type, value)``.
    """

    def __init__(
        self,
        sector: str,
        size_band: str,
        *,
        base_url: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        self._base_url = base_url or os.environ.get("RULES_BASE_URL", "http://rules:8084")
        self._sector = sector
        self._size_band = size_band
        self._timeout = timeout

    def __call__(self, adjustment_type: str, value: float) -> dict[str, Any] | None:
        from urllib.parse import quote, urlencode

        qs = urlencode({"sector": self._sector, "size_band": self._size_band, "value": value})
        url = f"{self._base_url}/benchmarks/adjustment/{quote(adjustment_type)}/position?{qs}"
        result = _http_get_json(url, timeout=self._timeout)
        return result if isinstance(result, dict) else None


class HttpDiligenceLoader:
    """Fetch the persisted diligence result from the agents service (M8).

    Reads the deal's runs and returns the ``diligence_result`` of the run
    matching ``run_id`` when given, else the latest run that has one.
    Legacy deals (no diligence run) return ``None``.
    """

    def __init__(self, base_url: str | None = None, *, timeout: float = 10.0) -> None:
        self._base_url = base_url or os.environ.get("AGENTS_BASE_URL", "http://agents:8085")
        self._timeout = timeout

    def load(self, deal_id: str, run_id: str | None = None) -> dict[str, Any] | None:
        data = _http_get_json(
            f"{self._base_url}/agents/runs?deal_id={deal_id}", timeout=self._timeout
        )
        runs = data.get("runs") if isinstance(data, dict) else None
        if not isinstance(runs, list):
            return None
        # The list endpoint returns every run; scope to this deal here and
        # walk newest-first so "latest diligence run" is deterministic.
        for run in reversed(runs):
            if not isinstance(run, dict) or run.get("deal_id") != deal_id:
                continue
            if run_id is not None and run.get("run_id") != run_id:
                continue
            result = run.get("diligence_result")
            if isinstance(result, dict):
                return result
            if run_id is not None:
                return None  # the requested run is legacy; do not substitute
        return None


def _http_get_json(url: str, *, timeout: float) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ValueError(f"GET {url} failed: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"GET {url} returned non-object JSON")
    return data


def _http_post_json(url: str, body: dict[str, Any] | None, *, timeout: float) -> dict[str, Any]:
    payload = b"{}" if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ValueError(f"POST {url} failed: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"POST {url} returned non-object JSON")
    return data


# --------------------------------------------------------------------------- assembly


class OutputPackService:
    """Assembles an :class:`OutputContext` from the four upstream inputs."""

    def __init__(
        self,
        *,
        af_loader: AdjustedFinancialsLoader,
        models_loader: ModelResultsLoader,
        coverage_loader: CoverageLoader,
        audit_loader: AuditExportLoader,
        materiality_threshold: float = DEFAULT_MATERIALITY_THRESHOLD,
        benchmark_loader: Any | None = None,
        evidence_loader: EvidenceLoader | None = None,
        diligence_loader: DiligenceLoader | None = None,
        show_valuation: bool | None = None,
    ) -> None:
        self._af = af_loader
        self._show_valuation = (
            SIGNAL_VALUATION_DEFAULT if show_valuation is None else show_valuation
        )
        self._models = models_loader
        self._coverage = coverage_loader
        self._audit = audit_loader
        self._materiality_threshold = materiality_threshold
        # AGENTS_25: callable(adjustment_type) -> {percentile, n, insufficient} |
        # None. When set, each adjustment row gets a benchmark chip vs the corpus.
        self._benchmark_loader = benchmark_loader
        self._evidence = evidence_loader
        self._diligence = diligence_loader

    def build_context(
        self,
        deal_id: str,
        *,
        run_id: str | None = None,
        benchmark_loader: Any | None = None,
    ) -> OutputContext:
        af = self._af.load(deal_id)
        run_id = run_id or af.run_id
        dcf = self._models.load_dcf(deal_id)
        lbo = self._models.load_lbo(deal_id)
        coverage_raw = self._coverage.load(deal_id)
        audit_raw = self._audit.load(deal_id)

        bridge = self._build_bridge(af)
        # AGENTS_25: a per-request loader (bound to THIS deal's sector/size_band)
        # overrides the deployment default, so the chip is right per deal — not
        # one sector per deployment (Fable review P2 #11).
        adjustments = self._build_adjustment_rows(af, benchmark_loader=benchmark_loader)
        red_flags = self._build_red_flags(af)
        model_section = self._build_model_section(dcf, lbo, af)
        coverage = self._build_coverage(coverage_raw)
        audit_ref = self._build_audit_ref(deal_id, audit_raw)
        signal = self._build_signal(af, bridge, red_flags, model_section)

        return OutputContext(
            deal_id=deal_id,
            run_id=run_id,
            generated_at=_now(),
            template_version=TEMPLATE_VERSION,
            rules_version=af.rule_versions[0] if af.rule_versions else None,
            confidence=af.confidence,
            signal=signal,
            bridge=bridge,
            adjustments=adjustments,
            red_flags=red_flags,
            model_section=model_section,
            coverage=coverage,
            audit_ref=audit_ref,
            excel_url=self._excel_url(dcf, lbo),
            diligence=self._build_diligence_section(deal_id, run_id),
        )

    def _build_diligence_section(self, deal_id: str, run_id: str) -> Any | None:
        """DD M8 section; ``None`` keeps legacy reports byte-identical.

        No loader configured or no diligence result for the run -> ``None``.
        A configured loader that fails -> explicit unavailable section, so
        the report never silently masquerades as a legacy report.
        """
        if self._diligence is None:
            return None
        from fany_output.diligence_section import (
            build_diligence_section,
            unavailable_section,
        )

        try:
            result = self._diligence.load(deal_id, run_id)
        except Exception as exc:
            log.warning("diligence section unavailable for %s: %s", deal_id, exc)
            return unavailable_section(str(exc))
        if result is None:
            return None
        try:
            return build_diligence_section(result)
        except Exception as exc:
            log.warning("diligence result invalid for %s: %s", deal_id, exc)
            return unavailable_section(f"invalid diligence result: {exc}")

    # --------------------------------------------------------- bridge
    def _build_bridge(self, af: AdjustedFinancials) -> EBITDABridge:
        """Reported -> adjusted EBITDA walk for the headline period.

        Steps are exactly the in-scope adjustments
        (:meth:`AdjustedFinancials.bridge_adjustments`), so the walk always
        ends on the adjusted figure; balance-sheet, prior-period and
        below-EBITDA adjustments stay in the adjustment log only.
        """
        reported = af.reported.ebitda
        scoped = sorted(
            af.bridge_adjustments(), key=lambda a: (a.line_item_ulid, a.rule_id or "", a.ulid)
        )
        adjusted = None if reported is None else reported + sum(a.delta_amount for a in scoped)
        delta_pct = _delta_pct(reported, adjusted)
        materiality = (
            "material"
            if delta_pct is not None and abs(delta_pct) >= self._materiality_threshold
            else "immaterial"
        )
        steps: list[BridgeStep] = []
        if reported is not None:
            steps.append(
                BridgeStep(label="Reported EBITDA", delta=0.0, running=reported, is_reported=True)
            )
            running = reported
            for adj in scoped:
                running += adj.delta_amount
                steps.append(
                    BridgeStep(
                        label=self._step_label(adj, af),
                        delta=adj.delta_amount,
                        running=running,
                        rule_id=adj.rule_id,
                        ifrs_ref=adj.ifrs_ref,
                        confidence=adj.confidence,
                        citation=Citation(entity_ulid=adj.ulid, label="adjustment"),
                    )
                )
            steps.append(
                BridgeStep(
                    label="Adjusted EBITDA",
                    delta=0.0,
                    running=running,
                    is_adjusted=True,
                    citation=Citation(entity_ulid=af.run_id, label="adjusted_financials"),
                )
            )
        return EBITDABridge(
            reported_ebitda=reported,
            adjusted_ebitda=adjusted,
            delta_pct=delta_pct,
            materiality_flag=materiality,
            steps=steps,
        )

    @staticmethod
    def _ordered_adjustments(af: AdjustedFinancials) -> list[AdjustmentLine]:
        """Adjustments ordered for a stable, readable waterfall.

        Sorted by (line_item_ulid, rule_id) so re-rendering a deal is
        deterministic (mirrors AGENTS_04/08 determinism invariants).
        """
        return sorted(
            af.adjustments,
            key=lambda a: (a.line_item_ulid, a.rule_id or "", a.ulid),
        )

    @staticmethod
    def _step_label(adj: AdjustmentLine, af: AdjustedFinancials) -> str:
        base = _line_label(adj.line_item_ulid, af)
        if adj.rule_id:
            return f"{base} — {adj.rule_id}"
        return base

    # --------------------------------------------------------- adjustment log
    def _build_adjustment_rows(
        self, af: AdjustedFinancials, *, benchmark_loader: Any | None = None
    ) -> list[AdjustmentRow]:
        rows: list[AdjustmentRow] = []
        for adj in self._ordered_adjustments(af):
            rows.append(
                AdjustmentRow(
                    line_item_ulid=adj.line_item_ulid,
                    canonical_label=_line_label(adj.line_item_ulid, af),
                    delta_amount=adj.delta_amount,
                    rationale=adj.rationale,
                    rule_id=adj.rule_id,
                    ifrs_ref=adj.ifrs_ref,
                    confidence=adj.confidence,
                    confidence_band=confidence_band(adj.confidence),
                    agent_name=adj.agent_name,
                    citation=Citation(entity_ulid=adj.ulid, label="adjustment"),
                    source_refs=self._source_refs_for(adj.ulid, adj.source_refs),
                    benchmark=self._load_benchmark(adj, af, benchmark_loader=benchmark_loader),
                )
            )
        return rows

    def _source_refs_for(self, entity_id: str, fallback: list[str]) -> list[SourceRef | str]:
        """Prefer page-aware evidence refs, falling back to producer source refs."""
        if self._evidence is not None:
            try:
                refs = self._evidence.load(entity_id)
            except Exception as exc:
                log.warning("failed to load evidence refs for %s: %s", entity_id, exc)
            else:
                if refs:
                    page_refs: list[SourceRef | str] = list(refs)
                    return page_refs
            source_refs: list[SourceRef | str] = []
            for ref in fallback:
                try:
                    source_refs.extend(self._evidence.load(ref))
                except Exception as exc:
                    log.warning("failed to load evidence refs for source %s: %s", ref, exc)
            if source_refs:
                return source_refs
        return list(fallback)

    def _load_benchmark(
        self, adj: AdjustmentLine, af: AdjustedFinancials, *, benchmark_loader: Any | None = None
    ) -> dict[str, Any] | None:
        """Fetch this adjustment's benchmark chip vs the sector corpus (AGENTS_25).

        Computes the adjustment's intensity (|delta| / reported EBITDA, %) — the
        same metric the corpus is keyed on — and asks the loader where it sits.
        A per-request ``benchmark_loader`` (bound to this deal's sector) wins
        over the deployment default (Fable review P2 #11).
        """
        loader = benchmark_loader or self._benchmark_loader
        adjustment_type = adj.rule_id or adj.agent_name
        if loader is None or not adjustment_type:
            return None
        reported = af.reported.ebitda
        if not reported:
            return None
        intensity = round(abs(adj.delta_amount) / abs(reported) * 100.0, 3)
        try:
            result: dict[str, Any] | None = loader(adjustment_type, intensity)
            return result
        except Exception:
            return None  # benchmark context is a nicety; never break the pack

    # --------------------------------------------------------- red flags
    def _build_red_flags(self, af: AdjustedFinancials) -> list[RedFlagRow]:
        rows: list[RedFlagRow] = [
            RedFlagRow(
                ulid=fl.ulid,
                category=fl.category,
                materiality=fl.materiality,
                confidence=fl.confidence,
                impact_estimate=self._flag_impact(fl, af),
                recommended_verification=fl.recommended_verification,
                rationale=self._flag_rationale(fl, af),
                rule_id=fl.rule_id,
                agent_name=fl.agent_name,
                citation=Citation(entity_ulid=fl.ulid, label="flag"),
                source_refs=self._source_refs_for(fl.ulid, fl.source_refs),
            )
            for fl in af.flags
        ]
        # PRD: ranked by materiality, then by impact, then by confidence.
        rows.sort(
            key=lambda r: (
                materiality_rank(r.materiality),
                -(r.impact_estimate or 0.0),
                -r.confidence,
                r.ulid,
            )
        )
        return rows

    @staticmethod
    def _flag_impact(fl: FlagLine, af: AdjustedFinancials) -> float | None:
        """Estimate the financial impact of a flag (PRD red-flags requirement).

        Priority:
        1. Sum the deltas of adjustments touching the flag's target line item
           (the most defensible — the engine quantified the impact).
        2. Fall back to the absolute value of the target line item itself (the
           amount at risk — e.g. a revenue-recognition flag's impact is the
           revenue line it concerns), so every flag carries an estimate rather
           than a silent ``None``.
        """
        linked = [a.delta_amount for a in af.adjustments if a.line_item_ulid == fl.target_ulid]
        if linked:
            return sum(linked)
        target_value = _line_value_for(af, fl.target_ulid)
        return abs(target_value) if target_value else None

    @staticmethod
    def _flag_rationale(fl: FlagLine, af: AdjustedFinancials) -> str:
        base = fl.category
        adj = next((a for a in af.adjustments if a.line_item_ulid == fl.target_ulid), None)
        if adj and adj.rationale:
            return f"{base}: {adj.rationale}"
        return base

    # --------------------------------------------------------- model section
    def _build_model_section(
        self,
        dcf: dict[str, Any] | None,
        lbo: dict[str, Any] | None,
        af: AdjustedFinancials,
    ) -> ModelSection:
        dcf_scenarios = self._scenario_rows(dcf, "dcf") if dcf else []
        lbo_scenarios = self._scenario_rows(lbo, "lbo") if lbo else []
        snapshot = (
            dcf.get("snapshot_version")
            if dcf and isinstance(dcf.get("snapshot_version"), str)
            else None
        )
        citation = None
        if dcf and dcf.get("run_id"):
            citation = Citation(entity_ulid=str(dcf["run_id"]), label="model.run")
        elif lbo and lbo.get("run_id"):
            citation = Citation(entity_ulid=str(lbo["run_id"]), label="model.run")
        return ModelSection(
            dcf_run_id=dcf.get("run_id") if dcf else None,
            lbo_run_id=lbo.get("run_id") if lbo else None,
            dcf_equity_value=dcf.get("equity_value") if dcf else None,
            lbo_irr=lbo.get("irr") if lbo else None,
            dcf_scenarios=dcf_scenarios,
            lbo_scenarios=lbo_scenarios,
            snapshot_version=snapshot,
            citation=citation,
        )

    @staticmethod
    def _scenario_rows(result: dict[str, Any], model: str) -> list[ModelScenarioRow]:
        scenarios = result.get("scenarios") if isinstance(result, dict) else None
        if not isinstance(scenarios, list):
            return []
        rows: list[ModelScenarioRow] = []
        for sc in scenarios:
            if not isinstance(sc, dict):
                continue
            rows.append(
                ModelScenarioRow(
                    name=str(sc.get("scenario", "")),
                    narrative=str(sc.get("narrative", "")),
                    outputs={
                        k: v
                        for k, v in sc.items()
                        if k in {"enterprise_value", "equity_value", "irr", "moic", "exit_ev"}
                    },
                )
            )
        return rows

    @staticmethod
    def _excel_url(dcf: dict[str, Any] | None, lbo: dict[str, Any] | None) -> str | None:
        models_base = os.environ.get("MODELS_BASE_URL", "http://models:8086")
        run_id = None
        if dcf and dcf.get("run_id"):
            run_id = dcf["run_id"]
        elif lbo and lbo.get("run_id"):
            run_id = lbo["run_id"]
        if not run_id:
            return None
        return f"{models_base}/models/{run_id}/excel"

    # --------------------------------------------------------- coverage
    @staticmethod
    def _build_coverage(raw: dict[str, Any]) -> CoverageMap:
        counts_raw = raw.get("counts")
        counts: dict[str, Any] = counts_raw if isinstance(counts_raw, dict) else {}
        return CoverageMap(
            analysed=list(raw.get("analysed") or []),
            missing=list(raw.get("missing") or []),
            requested=list(raw.get("requested") or []),
            not_applicable=list(raw.get("not_applicable") or []),
            counts={str(k): int(v) for k, v in counts.items() if isinstance(v, int)},
        )

    # --------------------------------------------------------- audit ref
    @staticmethod
    def _build_audit_ref(deal_id: str, raw: dict[str, Any]) -> AuditRef:
        audit_base = os.environ.get("AUDIT_BASE_URL", "http://audit:8087")
        count = raw.get("count")
        return AuditRef(
            deal_id=deal_id,
            audit_json_url=f"{audit_base}/audit/export/{deal_id}/download",
            schema_version=str(raw.get("schema_version", "1.0.0")),
            signature=raw.get("signature"),
            exported_at=raw.get("exported_at"),
            event_count=int(count) if isinstance(count, int) else len(raw.get("events") or []),
        )

    # --------------------------------------------------------- signal
    def _build_signal(
        self,
        af: AdjustedFinancials,
        bridge: EBITDABridge,
        red_flags: list[RedFlagRow],
        model_section: ModelSection,
    ) -> DealSignal:
        bands = [r.materiality for r in red_flags]
        sig = signal_for(
            af.confidence,
            bands,
            bridge.reported_ebitda,
            bridge.adjusted_ebitda,
        )
        qoe = qoe_rating(af.confidence, len(red_flags), bands)
        valuation = (
            ValuationRange(
                entry_multiple=None,
                dcf_equity_value=model_section.dcf_equity_value,
                lbo_irr=model_section.lbo_irr,
                lbo_moic=None,
                dcf_run_id=model_section.dcf_run_id,
                lbo_run_id=model_section.lbo_run_id,
                citation=model_section.citation,
            )
            if self._show_valuation
            else ValuationRange(withheld=True)
        )
        top_flags = red_flags[:3]
        bottom = self._bottom_line(af, sig, qoe, bridge, red_flags)
        return DealSignal(
            signal=sig,
            qoe=qoe,
            reported_ebitda=bridge.reported_ebitda,
            adjusted_ebitda=bridge.adjusted_ebitda,
            delta_pct=bridge.delta_pct,
            materiality_flag=bridge.materiality_flag,
            valuation=valuation,
            top_flags=top_flags,
            bottom_line=bottom,
        )

    @staticmethod
    def _bottom_line(
        af: AdjustedFinancials,
        sig: Any,
        qoe: Any,
        bridge: EBITDABridge,
        red_flags: list[RedFlagRow],
    ) -> str:
        """3-sentence conclusion (PRD Layer 1: "3-sentence bottom line")."""
        delta = bridge.delta_pct
        if delta is None:
            delta_txt = "no reported-vs-adjusted delta could be computed"
        else:
            delta_txt = (
                f"adjusted EBITDA moves {delta:+.1%} versus reported ({bridge.materiality_flag})"
            )
        critical = [r for r in red_flags if r.materiality.lower() == "critical"]
        if critical:
            flag_txt = (
                f"{len(critical)} critical flag(s) require verification before any proceed decision"
            )
        elif red_flags:
            flag_txt = (
                f"{len(red_flags)} flag(s) ranked by materiality; the top concerns are "
                + ", ".join(r.category for r in red_flags[:3])
                + "."
            )
        else:
            flag_txt = "no material red flags were surfaced by the engine"
        return (
            f"Signal: {sig.value} with a {qoe.value} quality of earnings "
            f"(confidence: {confidence_band(af.confidence)}); {delta_txt}. {flag_txt}. "
            "See the analysis pack for the full EBITDA bridge, red-flags report, "
            "and model section; every number cites the audit trail."
        )

    # --------------------------------------------------------- simulator spec
    def build_simulator_spec(self, deal_id: str, *, model: str = "dcf") -> SensitivitySimulatorSpec:
        """Build the embeddable sensitivity-simulator spec for AGENTS_10.

        The knobs mirror AGENTS_07's documented driving assumptions (growth,
        terminal growth, WACC for DCF; entry multiple, debt %, growth for
        LBO). The portal calls the AGENTS_07 recompute endpoint on change.
        """
        models_base = os.environ.get("MODELS_BASE_URL", "http://models:8086")
        if model == "dcf":
            knobs = [
                SensitivityKnob(
                    key="growth",
                    label="Revenue growth",
                    unit="%",
                    default=0.03,
                    min=-0.10,
                    max=0.20,
                    step=0.005,
                    source="analyst_override:dcf.growth",
                ),
                SensitivityKnob(
                    key="terminal_growth",
                    label="Terminal growth",
                    unit="%",
                    default=0.02,
                    min=0.0,
                    max=0.05,
                    step=0.005,
                    source="analyst_override:dcf.terminal_growth",
                ),
                SensitivityKnob(
                    key="wacc",
                    label="WACC",
                    unit="%",
                    default=0.09,
                    min=0.05,
                    max=0.15,
                    step=0.005,
                    source="damodaran:snapshot",
                ),
            ]
            output_keys = ["equity_value", "enterprise_value"]
            recompute = f"{models_base}/models/dcf?deal_id={deal_id}"
        else:
            knobs = [
                SensitivityKnob(
                    key="entry_multiple",
                    label="Entry EV/EBITDA",
                    unit="x",
                    default=8.0,
                    min=4.0,
                    max=14.0,
                    step=0.5,
                    source="analyst_override:lbo.entry_multiple",
                ),
                SensitivityKnob(
                    key="debt_pct",
                    label="Debt funding %",
                    unit="%",
                    default=0.5,
                    min=0.2,
                    max=0.8,
                    step=0.05,
                    source="analyst_override:lbo.debt_pct",
                ),
                SensitivityKnob(
                    key="growth",
                    label="Revenue growth",
                    unit="%",
                    default=0.03,
                    min=-0.05,
                    max=0.15,
                    step=0.005,
                    source="analyst_override:lbo.growth",
                ),
            ]
            output_keys = ["irr", "moic"]
            recompute = f"{models_base}/models/lbo?deal_id={deal_id}"
        return SensitivitySimulatorSpec(
            deal_id=deal_id,
            model=model,
            recompute_endpoint=recompute,
            knobs=knobs,
            output_keys=output_keys,
            template_version=TEMPLATE_VERSION,
        )


# --------------------------------------------------------------------------- store


@runtime_checkable
class PackStore(Protocol):
    """Persists rendered PDFs + audit JSON + Excel ref and serves URLs."""

    def put_pdf(self, deal_id: str, kind: str, content: bytes) -> str: ...

    def put_audit_json(self, deal_id: str, content: bytes) -> str: ...

    def get(self, url: str) -> bytes | None: ...


class NullPackStore:
    """In-memory store for hermetic tests + dev (no live object storage)."""

    def __init__(self, *, base_url: str = "http://output:8088") -> None:
        self._base_url = base_url
        self._blobs: dict[str, bytes] = {}

    def put_pdf(self, deal_id: str, kind: str, content: bytes) -> str:
        url = f"{self._base_url}/output/{deal_id}/{kind}.pdf"
        self._blobs[url] = content
        return url

    def put_audit_json(self, deal_id: str, content: bytes) -> str:
        url = f"{self._base_url}/output/{deal_id}/audit.json"
        self._blobs[url] = content
        return url

    def get(self, url: str) -> bytes | None:
        return self._blobs.get(url)


__all__ = [
    "AdjustedFinancialsLoader",
    "AuditExportLoader",
    "CoverageLoader",
    "DEFAULT_MATERIALITY_THRESHOLD",
    "EvidenceLoader",
    "HttpAdjustedFinancialsLoader",
    "HttpAuditExportLoader",
    "HttpBenchmarkLoader",
    "HttpCoverageLoader",
    "HttpEvidenceLoader",
    "HttpModelResultsLoader",
    "ModelResultsLoader",
    "NullPackStore",
    "OutputPackService",
    "PackStore",
]
