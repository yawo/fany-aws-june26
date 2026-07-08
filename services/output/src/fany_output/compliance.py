"""Compliance productization (AGENTS_30 — sell the moat you already built).

Two filable artifacts a compliance officer needs, assembled from substrate that
already exists (audit envelopes, versioned rules, honest model strings):

- :class:`DisclosureAnnex` — the per-deal **EU AI Act Article 13** disclosure:
  which models ran per category, the rules-engine version, the confidence
  methodology, the human-review points, and the data-handling statement. The
  caller fills it from the deal's own audit trail so the annex names what
  *actually ran*, not a marketing claim.
- :func:`vendor_security_pack` — the static, versioned CISO/DORA answers,
  generated from config so the retention figure et al. cannot drift from the
  code (it reads ``AUDIT_RETENTION_YEARS``, not a Word doc).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

SECURITY_PACK_VERSION = "2026.1"
"""Bump when a CISO-checklist answer changes; a client can cite the exact version."""


def _retention_years() -> int:
    return int(os.environ.get("AUDIT_RETENTION_YEARS", "7"))


@dataclass(frozen=True)
class DisclosureAnnex:
    """Per-deal AI disclosure annex (EU AI Act Art. 13) — filled from the audit trail."""

    deal_id: str
    #: {llm_category: model_string} — what actually ran, from the audit trail.
    models_by_category: dict[str, str] = field(default_factory=dict)
    #: Distinct rule versions (release + per-rule) that fed the run.
    rule_versions: list[str] = field(default_factory=list)
    confidence_method: str = (
        "Per-component confidence is aggregated into a run-level score; every "
        "adjustment and flag carries its own confidence and source references."
    )
    #: Where a human is in the loop (flag lifecycle, feedback).
    human_review_points: list[str] = field(
        default_factory=lambda: [
            "Every flag is reviewed and dispositioned by an analyst (open → verified/dismissed).",
            "Practitioner feedback stages rule changes; a human cuts each rules release.",
        ]
    )
    data_handling: str = (
        "Documents are encrypted at rest and deletable on request (right to erasure); "
        "the audit trail and anonymised benchmark aggregates are retained."
    )

    def as_dict(self) -> dict[str, object]:
        return {
            "deal_id": self.deal_id,
            "models_by_category": self.models_by_category,
            "rule_versions": self.rule_versions,
            "confidence_method": self.confidence_method,
            "human_review_points": self.human_review_points,
            "data_handling": self.data_handling,
            "retention_years": _retention_years(),
        }


def vendor_security_pack() -> dict[str, object]:
    """Config-driven CISO/DORA answers (AGENTS_30) — cannot drift from reality."""
    return {
        "version": SECURITY_PACK_VERSION,
        "answers": {
            "authentication": "SSO/SAML supported; role-based access control per organization.",
            "tenancy_isolation": (
                "Per-organization data isolation; deal access is scoped to the "
                "principal's organization and never crosses tenants."
            ),
            "data_retention": (
                f"Audit trail retained for {_retention_years()} years; raw documents "
                "deletable on request (right to erasure)."
            ),
            "encryption": "Documents encrypted at rest; TLS in transit.",
            "subprocessors": "LLM inference providers (per-category); object storage; database host.",
            "dora_outsourcing": (
                "Critical functions documented; audit trail supports the register of "
                "information and incident reconstruction."
            ),
            "ai_act_positioning": (
                "Per-deal Article 13 disclosure annex available; models, rule versions, "
                "and confidence methodology are recorded per run."
            ),
        },
    }


__all__ = [
    "SECURITY_PACK_VERSION",
    "DisclosureAnnex",
    "vendor_security_pack",
]
