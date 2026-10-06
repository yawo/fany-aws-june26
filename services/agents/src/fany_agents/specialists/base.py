"""Shared base for specialist accounting agents (AGENTS_06).

Each specialist is a :class:`SpecialistAgent` (AGENTS_05 protocol) that consumes
a graph slice + the rule outputs (``Adjustment[]`` + ``Flag[]``) for one deal
and returns an :class:`AgentResult` with evidence-backed adjustments/flags.

Design rules (AGENTS_06 implementation notes):
- Prefer rule-driven detection (from AGENTS_04) over free-form LLM judgment.
  Specialists *aggregate* + *interpret* rule outputs and graph evidence; they
  do not redefine rules.
- Cite graph entity ULIDs + verbatim source quotes in every adjustment/flag
  ``source_refs`` + ``rationale`` (audit-trail requirement).
- Every flag carries ``recommended_verification`` (PRD red-flags report
  requirement; EU AI Act Art. 14 human-oversight).
- Deterministic given fixed inputs + a seeded LLM: where the LLM is used, the
  prompt + response hash is recorded on the :class:`AgentResult` so the run is
  reproducible within the documented nondeterminism tolerance.
- A specialist that fails must return a ``failed`` :class:`AgentResult` rather
  than raising, so one specialist never crashes the run (AGENTS_05 contract).
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Protocol, runtime_checkable

from fany_config.financials import headline_period, primary_items

from fany_agents.protocol import Adjustment, AgentResult, Flag

log = logging.getLogger("fany_agents.specialists")


# --------------------------------------------------------------------------- LLM


@runtime_checkable
class JudgmentFn(Protocol):
    """Injectable ``fany_llm.chat_complete``-shaped callable.

    ``judgment_fn(category, messages) -> str`` so tests stay hermetic; production
    wires :func:`fany_llm.chat_complete`. Following the PRD routing strategy,
    specialists use ``judgment`` for anomaly reasoning and ``critical_flag``
    only for the highest-stakes flags.
    """

    def __call__(self, category: str, messages: list[dict[str, str]]) -> str: ...


def llm_judgment(
    judgment_fn: JudgmentFn | None,
    *,
    category: str,
    prompt: str,
) -> tuple[str, str]:
    """Run an LLM judgment deterministically, recording a prompt+response hash.

    Returns ``(response, reproducibility_hash)``. When ``judgment_fn`` is None
    (hermetic tests / no LLM configured) the response is the empty string and
    the hash records that no LLM was used, so callers can tell apart "LLM said
    nothing" from "LLM was not called". LLM failures degrade to an empty
    response with the exception recorded on the hash (the caller decides whether
    to emit a flag); a specialist must never crash on an LLM error.
    """
    if judgment_fn is None:
        return "", _hash(category, prompt, "", via="none")
    try:
        response = judgment_fn(category, [{"role": "user", "content": prompt}])
    except Exception as exc:
        log.warning("LLM %s judgment failed: %s", category, exc)
        return "", _hash(category, prompt, f"error:{exc}", via="error")
    return str(response), _hash(category, prompt, str(response), via="llm")


def _hash(category: str, prompt: str, response: str, *, via: str) -> str:
    payload = f"{category}|{via}|{prompt}|{response}".encode()
    return hashlib.sha256(payload).hexdigest()[:16]


# --------------------------------------------------------------------------- verdicts

#: Materiality bands, lowest first.
BANDS: tuple[str, ...] = ("low", "medium", "high", "critical")

_RISK_RE = re.compile(r"RISK\s*=\s*(low|medium|high)", re.I)
_REASON_RE = re.compile(r"(?:RATIONALE|ACTION)\s*=\s*([^;\n]+)", re.I)


def parse_verdict(response: str) -> tuple[str, str] | None:
    """``RISK=<low|medium|high>;RATIONALE=...`` -> ``(risk, rationale)``, or None."""
    risk = _RISK_RE.search(response or "")
    if risk is None:
        return None
    reasons = [m.strip() for m in _REASON_RE.findall(response)]
    return risk.group(1).lower(), "; ".join(r for r in reasons if r)


def apply_verdict(flag: Flag, verdict: tuple[str, str] | None, *, critical: bool, ref: str) -> Flag:
    """Let the LLM verdict set the flag's severity, confidence and rationale.

    The deterministic detection decides *whether* a flag exists; the model
    decides how severe it is, within one band of the deterministic baseline
    (a ``critical_flag`` call maps high/medium/low to critical/high/medium, so
    it confirms or vetoes the escalation). No verdict — no LLM configured, or
    an unparseable reply — leaves the flag exactly as detected.
    """
    if verdict is None:
        return flag
    risk, rationale = verdict
    target = BANDS.index(risk) + (1 if critical else 0)
    base = BANDS.index(flag.materiality) if flag.materiality in BANDS else 2
    band = BANDS[max(base - 1, min(base + 1, target))]
    confidence = {
        "high": min(0.95, flag.confidence + 0.05),
        "medium": flag.confidence,
        "low": max(0.3, flag.confidence - 0.2),
    }[risk]
    note = f" LLM assessment (risk={risk}, ref {ref})" + (f": {rationale}." if rationale else ".")
    return flag.model_copy(
        update={
            "materiality": band,
            "confidence": round(confidence, 4),
            "recommended_verification": flag.recommended_verification.rstrip() + note,
        }
    )


# --------------------------------------------------------------------------- graph


def line_items(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    """All ``LineItem`` nodes in the slice, stable-sorted by ULID."""
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    items = [n for n in nodes if isinstance(n, dict) and n.get("label") == "LineItem"]
    items.sort(key=lambda n: str(n.get("ulid", "")))
    return items


def current_items(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    """The headline period's primary-statement line items.

    Ratios like goodwill/equity or DSO must use one period's figures from the
    primary statements: never several years summed (REVIEW_OPUS_OCT C1), never
    a notes table counted twice.
    """
    items = line_items(graph_slice)
    return [dict(i) for i in primary_items(items, headline_period(items))]


def nodes_by_label(graph_slice: dict[str, Any], label: str) -> list[dict[str, Any]]:
    """All graph nodes with ``label`` == ``label`` (stable by ULID)."""
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    out = [n for n in nodes if isinstance(n, dict) and n.get("label") == label]
    out.sort(key=lambda n: str(n.get("ulid", "")))
    return out


def edges(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    raw = graph_slice.get("edges", []) if isinstance(graph_slice, dict) else []
    return [e for e in raw if isinstance(e, dict)]


def node_value(node: dict[str, Any]) -> float | None:
    value = node.get("value")
    if isinstance(value, int | float):
        return float(value)
    return None


def node_extra(node: dict[str, Any]) -> dict[str, Any]:
    extra = node.get("extra")
    return extra if isinstance(extra, dict) else {}


def node_text(node: dict[str, Any]) -> str:
    """Best-effort verbatim text for a non-line-item node (footnote/MD&A/news)."""
    extra = node_extra(node)
    parts = [str(node.get("name") or "")]
    if extra.get("text"):
        parts.append(str(extra["text"]))
    return " ".join(p for p in parts if p).strip()


def related_nodes(
    graph_slice: dict[str, Any],
    ulid: str,
    *,
    edge_type: str | None = None,
    direction: str = "out",
) -> list[dict[str, Any]]:
    """Nodes connected to ``ulid`` via edges (optionally filtered by type).

    ``direction`` is ``"out"`` (edges leaving ``ulid``), ``"in"`` (edges
    arriving), or ``"both"``. Resolves against the slice's ``nodes`` list so the
    returned dicts carry full provenance + canonical IFRS names.
    """
    by_ulid: dict[str, dict[str, Any]] = {}
    for node in graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []:
        if isinstance(node, dict):
            by_ulid[str(node.get("ulid", ""))] = node
    out: list[dict[str, Any]] = []
    for edge in edges(graph_slice):
        etype = str(edge.get("type") or "")
        if edge_type is not None and etype != edge_type:
            continue
        src = str(edge.get("from") or "")
        dst = str(edge.get("to") or "")
        if direction in ("out", "both") and src == ulid and dst in by_ulid:
            out.append(by_ulid[dst])
        if direction in ("in", "both") and dst == ulid and src in by_ulid:
            out.append(by_ulid[src])
    return out


def quote(text: str, *, limit: int = 200) -> str:
    """A verbatim, length-capped quote for the audit trail (AGENTS_03 contract)."""
    cleaned = " ".join(str(text).split())
    return cleaned[:limit]


def source_refs(*ulids: str | None) -> list[str]:
    """Compact, deduped, ordered source-ref list for an adjustment/flag."""
    seen: set[str] = set()
    out: list[str] = []
    for ulid in ulids:
        if not ulid:
            continue
        if ulid in seen:
            continue
        seen.add(ulid)
        out.append(ulid)
    return out


# --------------------------------------------------------------------------- base


class BaseSpecialist:
    """Shared scaffolding for the five specialists.

    Subclasses implement :meth:`analyse`, returning the adjustments + flags +
    confidence they derived from the graph slice + rule outputs. ``run`` wraps
    that in the failure contract (a raised exception becomes a ``failed``
    ``AgentResult``) and records the reproducibility hashes of any LLM calls.
    """

    #: Cited IFRS standard for this specialist's domain (override per agent).
    ifrs_domain: str = ""

    #: PRD LLM routing category this specialist uses for anomaly reasoning.
    judgment_category: str = "judgment"

    #: PRD LLM routing category for the highest-stakes flags only.
    critical_category: str = "critical_flag"

    def __init__(self, *, judgment_fn: JudgmentFn | None = None) -> None:
        self.judgment_fn = judgment_fn
        self._llm_hashes: list[str] = []
        self._tier: str | None = None

    # -- SpecialistAgent protocol -------------------------------------------------
    #: Specialist name (set by each subclass to match the harness routing).
    name: str = ""

    def run(
        self,
        *,
        deal_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]],
        rule_flags: list[dict[str, Any]],
        context: dict[str, Any] | None = None,
    ) -> AgentResult:
        self._llm_hashes = []
        # AGENTS_24: a screening run carries llm_category="fast_extract" in the
        # context. When set, every LLM call this specialist makes routes to the
        # fast tier's model (LLM_FAST_EXTRACT_OPENAI_MODEL) instead of judgment —
        # so screening is actually cheaper, not just document-capped.
        self._tier = (context or {}).get("llm_category")
        try:
            adjustments, flags, confidence = self.analyse(
                deal_id=deal_id,
                graph_slice=graph_slice,
                rule_adjustments=rule_adjustments,
                rule_flags=rule_flags,
                context=context or {},
            )
        except Exception as exc:
            log.warning("specialist %s failed: %s", self.name, exc)
            return AgentResult(
                agent_name=self.name,
                confidence=0.0,
                status="failed",
                error=str(exc),
                rationale=f"specialist raised: {exc}",
                source_refs=self._llm_hashes,
            )
        rationale = self.summarise(adjustments, flags, confidence)
        return AgentResult(
            agent_name=self.name,
            adjustments=adjustments,
            flags=flags,
            confidence=confidence,
            rationale=rationale,
            source_refs=list(self._llm_hashes),
        )

    # -- Hooks --------------------------------------------------------------
    def analyse(
        self,
        *,
        deal_id: str,
        graph_slice: dict[str, Any],
        rule_adjustments: list[dict[str, Any]],
        rule_flags: list[dict[str, Any]],
        context: dict[str, Any],
    ) -> tuple[list[Adjustment], list[Flag], float]:
        raise NotImplementedError

    def summarise(
        self,
        adjustments: list[Adjustment],
        flags: list[Flag],
        confidence: float,
    ) -> str:
        parts = [
            f"{self.name}: {len(adjustments)} adjustment(s), {len(flags)} flag(s)",
            f"confidence={confidence:.2f}",
        ]
        if self._llm_hashes:
            parts.append(f"llm_hashes={len(self._llm_hashes)}")
        return "; ".join(parts)

    # -- Helpers ------------------------------------------------------------
    def judge(self, *, prompt: str, category: str | None = None) -> str:
        """Run a seeded LLM judgment, recording the reproducibility hash.

        Under a screening run (``self._tier == "fast_extract"``) the call routes
        to the fast tier regardless of the requested category, so a screen uses
        the cheaper model everywhere."""
        resolved = category or self.judgment_category
        if self._tier == "fast_extract":
            resolved = self._tier
        response, repro_hash = llm_judgment(
            self.judgment_fn,
            category=resolved,
            prompt=prompt,
        )
        self._llm_hashes.append(repro_hash)
        return response

    def _evidence_quote(self, graph_slice: dict[str, Any], target_ulid: str) -> str:
        """Verbatim note text qualifying ``target_ulid``; the target's own filing first."""
        target_doc = next(
            (
                n.get("source_document_ulid")
                for n in line_items(graph_slice)
                if str(n.get("ulid", "")) == target_ulid
            ),
            None,
        )
        linked = [
            node
            for relation in ("QUALIFIES", "EXPLAINS", "REFERS_TO")
            for node in related_nodes(graph_slice, target_ulid, edge_type=relation)
        ]
        linked.sort(key=lambda n: n.get("source_document_ulid") != target_doc)
        for node in linked:
            text = self._node_text(node)
            if text:
                return quote(text)
        return ""

    @staticmethod
    def _linked_quotes(graph_slice: dict[str, Any], target_ulid: str) -> list[str]:
        """ULIDs of footnotes/MD&A/news linked to ``target_ulid`` (any direction)."""
        return [
            str(linked.get("ulid", ""))
            for relation in ("QUALIFIES", "EXPLAINS", "REFERS_TO", "CONTRADICTS")
            for linked in related_nodes(
                graph_slice, target_ulid, edge_type=relation, direction="both"
            )
        ]

    @staticmethod
    def _node_text(node: dict[str, Any]) -> str:
        extra = node.get("extra") or {}
        if isinstance(extra, dict) and extra.get("text"):
            return str(extra["text"])
        return str(node.get("name") or "")

    def assess(self, flag: Flag, *, prompt: str, critical: bool = False) -> Flag:
        """Ask the LLM to grade a deterministic flag and apply its verdict.

        Every LLM call a specialist pays for goes through here, so its answer
        always lands on the flag (REVIEW_OPUS_OCT C5): severity, confidence and
        a rationale (with the prompt+response hash) in the red-flags report.
        """
        category = self.critical_category if critical else self.judgment_category
        response = self.judge(prompt=prompt, category=category)
        return apply_verdict(
            flag, parse_verdict(response), critical=critical, ref=self._llm_hashes[-1]
        )


__all__ = [
    "BANDS",
    "BaseSpecialist",
    "apply_verdict",
    "current_items",
    "parse_verdict",
    "JudgmentFn",
    "edges",
    "line_items",
    "llm_judgment",
    "node_extra",
    "node_text",
    "node_value",
    "nodes_by_label",
    "quote",
    "related_nodes",
    "source_refs",
]
