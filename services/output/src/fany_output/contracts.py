"""Output-layer contracts (AGENTS_09).

These are the in-memory shapes the renderer consumes. They are deliberately
thin: they carry every number the PDF needs plus the citation ref (an audit
entity ULID) that AGENTS_08's ``GET /audit/trace/{entity_ulid}`` resolves to a
source. Nothing here mutates financials; model computation lives in
AGENTS_07 and adjustment/flag derivation in AGENTS_06.

PRD mapping:
    * Layer 1 one-page: :class:`DealSignal` + top-3 :class:`RedFlagRow` +
      bottom-line narrative + reported/adjusted EBITDA + valuation range.
    * Layer 2 analysis pack: :class:`EBITDABridge`, :class:`AdjustmentRow`
      log, ranked :class:`RedFlagRow`, model section, coverage map, audit ref.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

#: Versioned output template (AGENTS_09: "Templates versioned; the version
#: appears in output metadata (audit posture)"). Bumped on a structural change
#: to the PDF layout; additive content tweaks bump the minor.
TEMPLATE_VERSION: str = "1.1.0"  # 1.1: additive DD M8 diligence section


class Signal(StrEnum):
    """The PRD one-page investment signal (Proceed / Caution / Do not proceed)."""

    PROCEED = "Proceed"
    CAUTION = "Proceed with caution"
    DO_NOT_PROCEED = "Do not proceed"


class QoERating(StrEnum):
    """Quality-of-earnings rating (PRD Layer 1: High / Medium / Low)."""

    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


#: Materiality band ordering (PRD red-flags: "ranked by materiality, not by
#: category"). ``critical`` > ``high`` > ``medium`` > ``low``; unknowns sort last.
_MATERIALITY_ORDER: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def materiality_rank(band: str | None) -> int:
    """Return a sort key for a materiality band (lower = more material)."""
    if not band:
        return 99
    return _MATERIALITY_ORDER.get(str(band).lower(), 50)


def qoe_rating(confidence: float, flags_count: int, materiality_bands: list[str]) -> QoERating:
    """Derive a PRD QoE rating from run confidence + flag severity.

    Heuristic, deterministic, and documented so the audit trail can defend it:
    * any ``critical`` flag or confidence < 0.55  -> Low
    * any ``high`` flag, or confidence < 0.75     -> Medium
    * otherwise                                    -> High
    """
    bands = [b.lower() for b in materiality_bands]
    if "critical" in bands or confidence < 0.55:
        return QoERating.LOW
    if "high" in bands or confidence < 0.75 or flags_count >= 5:
        return QoERating.MEDIUM
    return QoERating.HIGH


def signal_for(
    confidence: float,
    materiality_bands: list[str],
    reported_ebitda: float | None,
    adjusted_ebitda: float | None,
) -> Signal:
    """Derive the one-page investment signal (PRD Layer 1).

    A deterministic, defensible policy:
    * a ``critical`` flag, or adjusted EBITDA materially below reported, or
      confidence below 0.5 -> Do not proceed.
    * any ``high`` flag, or a >10% EBITDA haircut, or confidence < 0.7 ->
      Proceed with caution.
    * otherwise -> Proceed.
    """
    bands = [b.lower() for b in materiality_bands]
    delta_pct = _delta_pct(reported_ebitda, adjusted_ebitda)
    if "critical" in bands or confidence < 0.5 or (delta_pct is not None and delta_pct <= -0.25):
        return Signal.DO_NOT_PROCEED
    if "high" in bands or confidence < 0.7 or (delta_pct is not None and delta_pct <= -0.10):
        return Signal.CAUTION
    return Signal.PROCEED


def confidence_band(confidence: float) -> str:
    """The PRD's three confidence labels.

    Confidences are not calibrated against analyst feedback yet, so outputs
    show the band only, never two-decimal pseudo-precision (REVIEW_OPUS_OCT M3).
    """
    if confidence >= 0.8:
        return "High"
    if confidence >= 0.6:
        return "Medium"
    return "Requires Verification"


def _delta_pct(reported: float | None, adjusted: float | None) -> float | None:
    if reported is None or adjusted is None or abs(reported) < 1e-9:
        return None
    return (adjusted - reported) / abs(reported)


class Citation(BaseModel):
    """A footnote-style reference tying a displayed number to an audit entity.

    ``entity_ulid`` is resolvable via AGENTS_08 ``GET /audit/trace/{entity_ulid}``
    (AGENTS_09: "Every number in the PDF must be citeable to an audit trail
    entity (render footnote-style refs)").
    """

    entity_ulid: str
    label: str = Field(..., description="Short label, e.g. 'rule.fired' or 'model.run'.")


class SourceRef(BaseModel):
    """Page-aware source-document reference for printed PDF footnotes.

    ``document_id`` is the source document or audit entity that can be resolved
    through the audit/evidence service. ``page`` is optional so older producers
    that only emit raw source-ref strings remain valid.
    """

    document_id: str
    page: int | None = None
    quote: str | None = None


class ValuationRange(BaseModel):
    """One-page valuation summary (entry multiple basis + DCF equity + LBO IRR)."""

    entry_multiple: float | None = None
    dcf_equity_value: float | None = None
    lbo_irr: float | None = None
    lbo_moic: float | None = None
    dcf_run_id: str | None = None
    lbo_run_id: str | None = None
    citation: Citation | None = None
    withheld: bool = Field(
        default=False,
        description=(
            "True when the deal signal hides the DCF/LBO range (REVIEW_OPUS_OCT H4: "
            "no valuation on top of an unvalidated EBITDA; FANY_SIGNAL_VALUATION=1 shows it)."
        ),
    )


class BridgeStep(BaseModel):
    """One labelled step in the reported -> adjusted EBITDA waterfall.

    The PRD calls the bridge "the single most important visual in the entire
    output": each step is a labelled adjustment with its delta + the citation
    that defends it. A terminal ``adjusted`` step closes the walk.
    """

    label: str
    delta: float = Field(..., description="Signed delta applied at this step (EUR).")
    running: float = Field(..., description="Running EBITDA after this step (EUR).")
    rule_id: str | None = None
    ifrs_ref: str | None = None
    confidence: float | None = None
    citation: Citation | None = None
    is_reported: bool = False
    is_adjusted: bool = False


class EBITDABridge(BaseModel):
    """Reported -> adjusted EBITDA waterfall (PRD Layer 2 §QoE bridge)."""

    reported_ebitda: float | None = Field(
        ..., description="None when the filings give no EBITDA (no EBIT + D&A pair)."
    )
    adjusted_ebitda: float | None
    delta_pct: float | None
    materiality_flag: str = Field(..., description="'material' | 'immaterial'.")
    steps: list[BridgeStep]


class AdjustmentRow(BaseModel):
    """One entry in the adjustment log (PRD Layer 2 §Adjustment log).

    Each row carries what was found, why adjusted, the CFI rule / accounting
    standard, and a confidence band (High / Medium / Requires Verification).
    """

    line_item_ulid: str
    canonical_label: str
    delta_amount: float
    rationale: str
    rule_id: str | None = None
    ifrs_ref: str | None = None
    confidence: float
    confidence_band: str
    agent_name: str | None = None
    citation: Citation
    source_refs: list[SourceRef | str] = Field(
        default_factory=list,
        description="Source document refs — rendered as [D.. p.N] footnotes (AGENTS_20).",
    )
    benchmark: dict[str, Any] | None = Field(
        default=None,
        description="AGENTS_25 chip: {percentile, n, insufficient} vs the sector corpus.",
    )


class RedFlagRow(BaseModel):
    """One ranked red flag (PRD Layer 2 §Red flags report).

    Ranked by materiality (not category); each carries estimated financial
    impact, confidence, and a concrete recommended verification step.
    """

    ulid: str
    category: str
    materiality: str
    confidence: float
    impact_estimate: float | None
    recommended_verification: str
    rationale: str
    rule_id: str | None = None
    agent_name: str | None = None
    citation: Citation
    source_refs: list[SourceRef | str] = Field(default_factory=list)


class ModelScenarioRow(BaseModel):
    name: str
    narrative: str
    outputs: dict[str, Any] = Field(default_factory=dict)


class ModelSection(BaseModel):
    """DCF + LBO side by side, three scenarios, single-driving-assumption notes."""

    dcf_run_id: str | None = None
    lbo_run_id: str | None = None
    dcf_equity_value: float | None = None
    lbo_irr: float | None = None
    dcf_scenarios: list[ModelScenarioRow] = Field(default_factory=list)
    lbo_scenarios: list[ModelScenarioRow] = Field(default_factory=list)
    snapshot_version: str | None = None
    citation: Citation | None = None


class CoverageMap(BaseModel):
    """Data-room coverage (PRD Layer 2 §Data room coverage map).

    Rendered by calling ``GET /documents/{deal_id}/coverage`` (AGENTS_01).
    """

    analysed: list[dict[str, Any]] = Field(default_factory=list)
    missing: list[dict[str, Any]] = Field(default_factory=list)
    requested: list[dict[str, Any]] = Field(default_factory=list)
    not_applicable: list[dict[str, Any]] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)


class DealSignal(BaseModel):
    """The PRD one-page deal signal block."""

    signal: Signal
    qoe: QoERating
    reported_ebitda: float | None
    adjusted_ebitda: float | None
    delta_pct: float | None
    materiality_flag: str
    valuation: ValuationRange
    top_flags: list[RedFlagRow] = Field(default_factory=list)
    bottom_line: str = Field(..., description="3-sentence human-readable conclusion.")


class AuditRef(BaseModel):
    """Link to the AGENTS_08 audit trail JSON export for the deal."""

    deal_id: str
    audit_json_url: str
    schema_version: str
    signature: str | None = None
    exported_at: str | None = None
    event_count: int = 0


class DiligenceFindingRow(BaseModel):
    """One finding as rendered in the DD report section (M8).

    Only ``accepted`` findings are eligible conclusions; every other status
    is rendered with its label and never represented as accepted. A numeric
    amount is carried only with a resolvable citation or an explicit
    assumption label — otherwise ``amount`` is withheld and
    ``amount_label`` says why (plan §3.4).
    """

    finding_id: str
    title: str
    category: str
    status: str
    eligible_as_conclusion: bool = False
    amount: float | None = None
    currency: str | None = None
    amount_label: str | None = None
    price_destination: str = "not_assessed"
    price_impact_amount: float | None = None
    reviewer: str | None = None
    support_grade: str | None = None  # FDD A-D; None = not graded (legacy)
    citations: list[str] = Field(default_factory=list)


class DiligenceOpenItemRow(BaseModel):
    title: str
    why_it_matters: str = ""
    status: str = "open"
    blocking_workstreams: list[str] = Field(default_factory=list)


class DiligenceStageRow(BaseModel):
    workstream: str
    status: str
    reason: str | None = None
    skill_id: str | None = None
    skill_version: str | None = None


class DiligenceSection(BaseModel):
    """DD report section (M8): workflow/reliability status, reviewed
    findings, open items and citations, consumed from a persisted
    ``DiligenceResult``. Absent (``None`` on the context) for legacy runs.
    """

    available: bool = True
    unavailable_reason: str | None = None
    workflow: str = "financial_dd"
    workflow_version: str | None = None
    schema_version: str | None = None
    as_of: str | None = None
    conclusion_status: str = "not_assessed"
    reliability: str | None = None  # None = reconciliation not assessed
    conditional: bool = False
    conditional_reasons: list[str] = Field(default_factory=list)
    readiness: str | None = None
    stages: list[DiligenceStageRow] = Field(default_factory=list)
    findings: list[DiligenceFindingRow] = Field(default_factory=list)
    open_items: list[DiligenceOpenItemRow] = Field(default_factory=list)
    finding_counts: dict[str, int] = Field(default_factory=dict)
    # M9+: one honest summary line per optional workstream assessment.
    workstream_summaries: list[str] = Field(default_factory=list)


class OutputContext(BaseModel):
    """Everything the renderer needs to produce both PDFs for one deal.

    Assembled by :class:`OutputPackService` from the adjusted financials,
    model results, coverage map, and audit export. Every numeric field that
    appears in the PDF carries a :class:`Citation` so the citation test can
    assert "every displayed number has a citation resolvable via /audit/trace".
    """

    deal_id: str
    run_id: str
    generated_at: str
    template_version: str = TEMPLATE_VERSION
    rules_version: str | None = None
    confidence: float
    signal: DealSignal
    bridge: EBITDABridge
    adjustments: list[AdjustmentRow] = Field(default_factory=list)
    red_flags: list[RedFlagRow] = Field(default_factory=list)
    model_section: ModelSection
    coverage: CoverageMap
    audit_ref: AuditRef
    excel_url: str | None = None
    # DD M8: optional diligence section; None = legacy run, report unchanged.
    diligence: DiligenceSection | None = None


class OutputBundle(BaseModel):
    """``POST /output/pack`` response contract (AGENTS_09).

    Shape: ``{one_page_pdf_url, analysis_pack_pdf_url, audit_json_url,
    excel_url, generated_at, template_version}`` (AGENTS_09 "Contracts you
    publish").
    """

    deal_id: str
    one_page_pdf_url: str
    analysis_pack_pdf_url: str
    audit_json_url: str
    excel_url: str | None = None
    generated_at: str
    template_version: str = TEMPLATE_VERSION


class SensitivityKnob(BaseModel):
    """One adjustable assumption in the embeddable simulator."""

    key: str
    label: str
    unit: str = ""
    default: float
    min: float
    max: float
    step: float = 0.01
    source: str = Field(..., description="audit source ref (snapshot/ULID/override).")


class SensitivitySimulatorSpec(BaseModel):
    """Embeddable sensitivity-simulator spec (consumed by AGENTS_10).

    The portal hosts the web simulator; this spec is the contract AGENTS_09
    publishes so the portal knows which knobs to expose and which model
    endpoint to call on change. The model API itself lives in AGENTS_07
    (``POST /models/dcf``); the spec only describes inputs + the recomputation
    endpoint, never computation.
    """

    deal_id: str
    model: str = Field(..., description="'dcf' | 'lbo'.")
    recompute_endpoint: str = Field(
        ..., description="AGENTS_07 endpoint the portal calls on knob change."
    )
    knobs: list[SensitivityKnob]
    output_keys: list[str]
    snapshot_version: str | None = None
    template_version: str = TEMPLATE_VERSION


__all__ = [
    "AdjustmentRow",
    "AuditRef",
    "BridgeStep",
    "Citation",
    "CoverageMap",
    "DealSignal",
    "DiligenceFindingRow",
    "DiligenceOpenItemRow",
    "DiligenceSection",
    "DiligenceStageRow",
    "EBITDABridge",
    "ModelScenarioRow",
    "ModelSection",
    "OutputBundle",
    "OutputContext",
    "QoERating",
    "RedFlagRow",
    "SensitivityKnob",
    "SensitivitySimulatorSpec",
    "Signal",
    "SourceRef",
    "TEMPLATE_VERSION",
    "ValuationRange",
    "materiality_rank",
    "qoe_rating",
    "signal_for",
]
