"""Coverage map → document request list (AGENTS_31).

The coverage map already knows what is missing; the analyst still hand-writes
the request email to the seller's advisor. This generates it: a ranked list of
what to request, *why it matters*, and *which analysis it blocks*, in en/fr, as
copyable text. Tracking is free — it derives from the checklist each call, so
marking an item ``received`` (or ingesting a document of that kind) drops it on
the next run.
"""

from __future__ import annotations

from typing import Any

# Per doc-kind: why it matters + which analysis it blocks + rank (lower first).
# Bilingual so the request email goes out in the seller advisor's language.
_KIND_META: dict[str, dict[str, Any]] = {
    "annual_report": {
        "rank": 1,
        "why": {
            "en": "Primary source for reported financials.",
            "fr": "Source principale des états financiers publiés.",
        },
        "blocks": {
            "en": "EBITDA normalisation, quality of earnings",
            "fr": "Normalisation de l'EBITDA, qualité des résultats",
        },
    },
    "audit_opinion": {
        "rank": 2,
        "why": {
            "en": "Confirms the financials were audited and any qualifications.",
            "fr": "Confirme l'audit des comptes et d'éventuelles réserves.",
        },
        "blocks": {
            "en": "Confidence weighting, going-concern assessment",
            "fr": "Pondération de confiance, continuité d'exploitation",
        },
    },
    "covenant_compliance": {
        "rank": 3,
        "why": {
            "en": "Needed to test headroom against lender covenants.",
            "fr": "Nécessaire pour tester la marge sur les covenants.",
        },
        "blocks": {
            "en": "Covenant headroom, leverage analysis",
            "fr": "Marge de covenant, analyse de l'endettement",
        },
    },
    "interim": {
        "rank": 4,
        "why": {
            "en": "Latest trading — bridges the gap since year-end.",
            "fr": "Activité récente — comble l'écart depuis la clôture.",
        },
        "blocks": {
            "en": "Run-rate EBITDA, working-capital trend",
            "fr": "EBITDA en rythme annuel, tendance du BFR",
        },
    },
    "management_letter": {
        "rank": 5,
        "why": {
            "en": "Surfaces control weaknesses the auditor raised.",
            "fr": "Révèle les faiblesses de contrôle signalées par l'auditeur.",
        },
        "blocks": {
            "en": "Control-environment red flags",
            "fr": "Signaux d'alerte sur l'environnement de contrôle",
        },
    },
}

_FALLBACK = {
    "rank": 9,
    "why": {
        "en": "Requested to complete the data room.",
        "fr": "Demandé pour compléter la data room.",
    },
    "blocks": {"en": "Overall coverage", "fr": "Couverture globale"},
}

# Keep in sync with fany_output.generators._COMPLIANCE_LABELS req_* keys (the
# .txt and the letterhead PDF are the same advisor deliverable).
_LABELS = {
    "en": {"title": "Document request list", "why": "Why", "blocks": "Blocks", "status": "Status"},
    "fr": {
        "title": "Liste de documents demandés",
        "why": "Pourquoi",
        "blocks": "Bloque",
        "status": "Statut",
    },
}


def _lang(language: str) -> str:
    return language if language in ("en", "fr") else "en"


def build_request_list(coverage: dict[str, Any], language: str = "en") -> list[dict[str, Any]]:
    """Ranked request list from a coverage map (missing + already-requested).

    Received/analysed kinds are excluded — the list is derived, so it updates
    itself as the data room fills.
    """
    lang = _lang(language)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for status in ("missing", "requested"):
        for entry in coverage.get(status, []):
            kind = entry.get("kind") if isinstance(entry, dict) else str(entry)
            if not kind or kind in seen:
                continue
            seen.add(kind)
            meta = _KIND_META.get(kind, _FALLBACK)
            items.append(
                {
                    "kind": kind,
                    "why": meta["why"][lang],
                    "blocks": meta["blocks"][lang],
                    "status": status,
                    "rank": meta["rank"],
                }
            )
    items.sort(key=lambda i: (i["rank"], i["kind"]))
    return items


def request_list_text(items: list[dict[str, Any]], language: str = "en") -> str:
    """Copyable plain-text request list (paste into the advisor email)."""
    lang = _lang(language)
    lab = _LABELS[lang]
    lines = [lab["title"], ""]
    for i, item in enumerate(items, start=1):
        lines.append(f"{i}. {item['kind']}")
        lines.append(f"   {lab['why']}: {item['why']}")
        lines.append(f"   {lab['blocks']}: {item['blocks']}")
    return "\n".join(lines)


__all__ = ["build_request_list", "request_list_text"]
