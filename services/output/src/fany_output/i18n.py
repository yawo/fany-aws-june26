"""Multi-language report labels for the one-page + analysis-pack PDFs.

The M16 gate ("the one-pager renders in French") is the beachhead deliverable:
a Belgian/French fund shows the IC a French one-pager. The generators
(meeting/screening/delta) were already bilingual via their own ``LABELS``; this
module is the same mechanism for the :class:`~fany_output.render.PackRenderer`.

Labels are the static chrome (section headers, column titles, connective
words). Engine content (rationales, verifications, narratives) is passed
through as produced — label-level i18n only, matching the generators.

# ponytail: hand-authored en/fr; add nl/de rows when a customer needs them.
# An LLM translation pass is Year-2 (``translate_labels`` below is the seam).
"""

from __future__ import annotations

SUPPORTED_LANGUAGES: dict[str, str] = {
    "en": "English",
    "fr": "French",
}

#: Static label table for the pack renderer. ``en`` is the canonical key set;
#: every other language MUST carry the same keys (asserted in tests).
PACK_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "signal_title": "Fany deal signal",
        "pack_title": "Fany analysis pack",
        "run": "Run",
        "generated": "generated",
        "template": "template",
        "rules": "rules",
        "schema": "schema",
        "confidence": "confidence",
        "reported_ebitda": "Reported EBITDA",
        "adjusted_ebitda": "Adjusted EBITDA",
        "delta_vs_reported": "Δ vs reported",
        "qoe_rating": "QoE rating",
        "valuation_range": "Valuation range",
        "dcf_equity": "DCF equity value",
        "lbo_irr_entry": "LBO IRR @ entry",
        "top3_flags": "Top 3 flags",
        "category": "Category",
        "materiality": "Materiality",
        "est_impact": "Est. impact",
        "verify": "Verify",
        "no_material_flags": "No material red flags surfaced.",
        "bottom_line": "Bottom line",
        "adjustment_intensity": "Adjustment intensity vs sector",
        "audit_trail": "Audit trail",
        "sec_bridge": "1. Quality of earnings bridge",
        "sec_adjustments": "2. Adjustment log",
        "sec_flags": "3. Red flags report",
        "sec_model": "4. Financial model — DCF + LBO",
        "sec_audit": "5. Audit trail",
        "sec_coverage": "6. Data room coverage map",
        "sec_diligence": "7. Due diligence",
        "dd_workflow": "Workflow",
        "dd_conclusion": "Conclusion",
        "dd_reliability": "Reconciliation reliability",
        "dd_readiness": "Data-room readiness",
        "dd_conditional": "CONDITIONAL — downstream results are capped",
        "dd_not_assessed": "not assessed",
        "dd_unavailable": "Diligence result unavailable",
        "dd_findings": "Findings (only accepted findings are conclusions)",
        "dd_open_items": "Open items",
        "dd_no_open_items": "No open items.",
        "dd_status": "Status",
        "dd_amount": "Amount",
        "dd_citations": "Citations",
        "dd_grade": "Grade",
        "bridge_chart_title": "EBITDA bridge — reported → adjusted",
        "no_adjustments": "No adjustments were proposed by the engine.",
        "col_line_item": "Line item",
        "col_delta_eur": "Δ (EUR)",
        "col_rule_std": "Rule / standard",
        "col_confidence": "Confidence",
        "col_rationale": "Rationale",
        "no_flags": "No red flags were surfaced by the engine.",
        "col_recommended": "Recommended verification",
        "dcf_run": "DCF run",
        "lbo_irr_base": "LBO IRR (base)",
        "lbo_run": "LBO run",
        "damodaran": "Damodaran snapshot",
        "dcf_scenarios": "DCF scenarios",
        "lbo_scenarios": "LBO scenarios",
        "col_scenario": "Scenario",
        "col_narrative": "Narrative",
        "col_key_output": "Key output",
        "audit_json": "Audit trail (JSON)",
        "schema_version": "Schema version",
        "events": "Events",
        "signature": "Signature",
        "exported_at": "Exported at",
        "cov_analysed": "Analysed",
        "cov_missing": "Missing",
        "cov_requested": "Requested (not received)",
        "cov_not_applicable": "Not applicable",
        "cov_counts": "Counts",
        "footnote_citations": "Citations (resolvable via GET /audit/trace/{entity_ulid}):",
        "footnote_sources": "Source documents (resolvable via GET /audit/trace/{entity_ulid}):",
        "audit_entity": "audit entity",
    },
    "fr": {
        "signal_title": "Signal de transaction Fany",
        "pack_title": "Dossier d'analyse Fany",
        "run": "Analyse",
        "generated": "généré le",
        "template": "modèle",
        "rules": "règles",
        "schema": "schéma",
        "confidence": "confiance",
        "reported_ebitda": "EBITDA publié",
        "adjusted_ebitda": "EBITDA ajusté",
        "delta_vs_reported": "Δ vs publié",
        "qoe_rating": "Notation QoE",
        "valuation_range": "Fourchette de valorisation",
        "dcf_equity": "Valeur des capitaux propres (DCF)",
        "lbo_irr_entry": "TRI LBO à l'entrée",
        "top3_flags": "3 principaux signaux",
        "category": "Catégorie",
        "materiality": "Matérialité",
        "est_impact": "Impact estimé",
        "verify": "Vérifier",
        "no_material_flags": "Aucun signal d'alerte significatif.",
        "bottom_line": "Conclusion",
        "adjustment_intensity": "Intensité des ajustements vs secteur",
        "audit_trail": "Piste d'audit",
        "sec_bridge": "1. Passerelle de qualité des résultats",
        "sec_adjustments": "2. Journal des ajustements",
        "sec_flags": "3. Rapport des signaux d'alerte",
        "sec_model": "4. Modèle financier — DCF + LBO",
        "sec_audit": "5. Piste d'audit",
        "sec_coverage": "6. Carte de couverture de la data room",
        "sec_diligence": "7. Due diligence",
        "dd_workflow": "Workflow",
        "dd_conclusion": "Conclusion",
        "dd_reliability": "Fiabilité de la réconciliation",
        "dd_readiness": "Préparation de la data room",
        "dd_conditional": "CONDITIONNEL — résultats en aval plafonnés",
        "dd_not_assessed": "non évalué",
        "dd_unavailable": "Résultat de due diligence indisponible",
        "dd_findings": "Constats (seuls les constats acceptés sont des conclusions)",
        "dd_open_items": "Points ouverts",
        "dd_no_open_items": "Aucun point ouvert.",
        "dd_status": "Statut",
        "dd_amount": "Montant",
        "dd_citations": "Citations",
        "dd_grade": "Note",
        "bridge_chart_title": "Passerelle EBITDA — publié → ajusté",
        "no_adjustments": "Aucun ajustement proposé par le moteur.",
        "col_line_item": "Poste",
        "col_delta_eur": "Δ (EUR)",
        "col_rule_std": "Règle / norme",
        "col_confidence": "Confiance",
        "col_rationale": "Justification",
        "no_flags": "Aucun signal d'alerte détecté par le moteur.",
        "col_recommended": "Vérification recommandée",
        "dcf_run": "Analyse DCF",
        "lbo_irr_base": "TRI LBO (base)",
        "lbo_run": "Analyse LBO",
        "damodaran": "Instantané Damodaran",
        "dcf_scenarios": "Scénarios DCF",
        "lbo_scenarios": "Scénarios LBO",
        "col_scenario": "Scénario",
        "col_narrative": "Récit",
        "col_key_output": "Résultat clé",
        "audit_json": "Piste d'audit (JSON)",
        "schema_version": "Version du schéma",
        "events": "Événements",
        "signature": "Signature",
        "exported_at": "Exporté le",
        "cov_analysed": "Analysé",
        "cov_missing": "Manquant",
        "cov_requested": "Demandé (non reçu)",
        "cov_not_applicable": "Non applicable",
        "cov_counts": "Décomptes",
        "footnote_citations": "Citations (résolubles via GET /audit/trace/{entity_ulid}) :",
        "footnote_sources": "Documents sources (résolubles via GET /audit/trace/{entity_ulid}) :",
        "audit_entity": "entité d'audit",
    },
}


def pack_labels(language: str | None) -> dict[str, str]:
    """Return the label table for ``language``, falling back to English.

    Unknown/None languages fall back rather than raising — a report must always
    render, in the worst case in English.
    """
    return PACK_LABELS.get((language or "en").lower(), PACK_LABELS["en"])


def translate_labels(labels: dict[str, str], target_lang: str) -> dict[str, str]:
    """Year-2 seam for LLM-powered translation of dynamic label sets.

    # ponytail: pass-through until the LLM translation integration lands.
    """
    if target_lang not in SUPPORTED_LANGUAGES:
        raise ValueError(
            f"unsupported language {target_lang!r}; supported: {', '.join(SUPPORTED_LANGUAGES)}"
        )
    return dict(labels)


__all__ = ["PACK_LABELS", "SUPPORTED_LANGUAGES", "pack_labels", "translate_labels"]
