"""IFRS normalisation service (AGENTS_02).

Resolves a reported line-item label in a given jurisdiction + statement to a
canonical IFRS name with a confidence score.

Resolution order (AGENTS_02 implementation notes):
    1. Deterministic map (``data/ifrs/mappings.json``) — exact, case-insensitive,
       diacritic-folded match. Confidence 1.0.
    2. Fuzzy match against the deterministic map keys + canonical taxonomy
       (difflib ratio, normalised). Confidence = ratio.
    3. LLM fallback via ``fany_llm`` (``fast_extract``). Confidence from the
       model's self-reported certainty; capped below deterministic.

Confidence < REVIEW_THRESHOLD (0.7) returns
``status="pending_review", canonical=None`` so AGENTS_08 can route it through
the feedback loop (AGENTS_02 implementation notes).
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fany_config.ifrs_vocabulary import ifrs_data_root

from fany_graph.ifrs.coverage import get_coverage_stats

log = logging.getLogger("fany_graph.ifrs")

#: Confidence below which a result is flagged for human review (AGENTS_02).
REVIEW_THRESHOLD: float = 0.7

#: Below this fuzzy ratio the deterministic map is treated as no match.
FUZZY_MIN_RATIO: float = 0.6

#: A fuzzy match is accepted only this close to a known label (plurals,
#: punctuation, OCR spacing); looser matches go to review. At 0.7 the real
#: Wirecard filings mapped "Customer relationships" to D&A.
FUZZY_ACCEPT_RATIO: float = 0.85

#: A trailing parenthetical: "(EBIT)", "(EBT)", "(note 4)".
_TRAILING_PAREN_RE = re.compile(r"\s*\([^()]*\)\s*$")

#: Default data root: ``FANY_IFRS_DATA_ROOT`` or the repo's ``data/ifrs``.
#: Overridable for tests via the constructor.
DEFAULT_DATA_ROOT = ifrs_data_root()


@dataclass(frozen=True)
class NormalisationResult:
    """Result of normalising a single reported label."""

    reported_label: str
    jurisdiction: str
    statement: str
    canonical_ifrs: str | None
    confidence: float
    rule_id: str | None
    status: str  # "ok" | "pending_review"
    via: str  # "deterministic" | "fuzzy" | "llm" | "none"
    ifrs_mapping_version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "reported_label": self.reported_label,
            "jurisdiction": self.jurisdiction,
            "statement": self.statement,
            "canonical_ifrs": self.canonical_ifrs,
            "confidence": round(self.confidence, 4),
            "rule_id": self.rule_id,
            "status": self.status,
            "via": self.via,
            "ifrs_mapping_version": self.ifrs_mapping_version,
        }


@dataclass
class _Mapping:
    reported_label: str
    jurisdiction: str
    statement: str
    canonical_ifrs: str
    rule_id: str


@dataclass
class IFRSNormaliser:
    """IFRS normalisation service.

    Loads the canonical taxonomy + deterministic mappings once. The LLM
    fallback is injected so tests stay hermetic; the production path uses
    ``fany_llm.chat_complete``.
    """

    data_root: Path | None = None
    llm_fallback: Any | None = None
    ifrs_mapping_version: str = "1.0.0"
    taxonomy_version: str = "1.0.0"
    _mappings: list[_Mapping] = field(default_factory=list)
    _canonical_names: list[str] = field(default_factory=list)
    _loaded: bool = False
    # Folded-label indexes: (jx, statement, label) -> (jx, label) -> label.
    _by_scope: dict[tuple[str, ...], _Mapping] = field(default_factory=dict)
    _folded: list[tuple[str, _Mapping]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.data_root is None:
            self.data_root = DEFAULT_DATA_ROOT
        self.load()

    def load(self) -> None:
        """Load taxonomy + mappings from ``data_root``. Idempotent (AGENTS_02)."""
        root = self.data_root or DEFAULT_DATA_ROOT
        taxonomy_path = root / "canonical_taxonomy.json"
        mappings_json = root / "mappings.json"
        names: list[str] = []
        if taxonomy_path.exists():
            data = json.loads(taxonomy_path.read_text(encoding="utf-8"))
            self.taxonomy_version = data.get("version", self.taxonomy_version)
            for cat_names in data.get("categories", {}).values():
                names.extend(cat_names)
        if mappings_json.exists():
            data = json.loads(mappings_json.read_text(encoding="utf-8"))
            self.ifrs_mapping_version = data.get(
                "ifrs_mapping_version", data.get("version", self.ifrs_mapping_version)
            )
            self._mappings = [
                _Mapping(
                    reported_label=m["reported_label"],
                    jurisdiction=m["jurisdiction"],
                    statement=m["statement"],
                    canonical_ifrs=m["canonical_ifrs"],
                    rule_id=m["rule_id"],
                )
                for m in data.get("mappings", [])
            ]
        names.extend(m.canonical_ifrs for m in self._mappings)
        self._canonical_names = sorted(set(names))
        # First mapping wins per scope key, matching the old linear scan order.
        self._folded = [(self._fold(m.reported_label), m) for m in self._mappings]
        self._by_scope = {}
        for folded, m in self._folded:
            for key in (
                (m.jurisdiction, m.statement, folded),
                (m.jurisdiction, folded),
                (folded,),
                ("~", m.statement, self._compact(folded)),
                ("~", self._compact(folded)),
            ):
                self._by_scope.setdefault(key, m)
        self._loaded = True
        log.debug(
            "IFRS normaliser loaded: %d mappings, %d canonical names (v%s)",
            len(self._mappings),
            len(self._canonical_names),
            self.ifrs_mapping_version,
        )

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _fold(text: str) -> str:
        """Case + diacritic + whitespace fold for robust matching."""
        nfkd = unicodedata.normalize("NFKD", text)
        folded = "".join(c for c in nfkd if not unicodedata.combining(c))
        return " ".join(folded.lower().split())

    #: Words whose swap flips a line's meaning; fuzzy matching never crosses them
    #: ("Earnings after tax" must not become ProfitBeforeTax).
    _OPPOSITES: tuple[tuple[str, str], ...] = (
        ("before", "after"),
        ("vor", "nach"),
        ("avant", "apres"),
        ("voor", "na"),
        ("current", "noncurrent"),
    )

    @classmethod
    def _opposed(cls, a: str, b: str) -> bool:
        """True when ``a`` and ``b`` sit on opposite sides of an opposite pair."""

        def has(words: list[str], token: str) -> bool:
            # Short tokens ("vor", "na") must be whole words, not substrings.
            return any(w == token if len(token) <= 4 else token in w for w in words)

        def side(text: str, x: str, y: str) -> str | None:
            words = text.replace("-", "").split()
            if has(words, y):  # y first: "noncurrent" contains "current"
                return y
            return x if has(words, x) else None

        for x, y in cls._OPPOSITES:
            sa, sb = side(a, x, y), side(b, x, y)
            if sa and sb and sa != sb:
                return True
        # A subtotal only matches a subtotal: "Total non-current assets" is
        # not "Impairment of non-current assets".
        totals = ("total", "summe", "totaal", "gesamt", "sous-total")
        return any(t in a for t in totals) != any(t in b for t in totals)

    @staticmethod
    def _compact(folded: str) -> str:
        return "".join(c for c in folded if c.isalnum())

    @staticmethod
    def _ratio(a: str, b: str) -> float:
        """Token-sort difflib ratio (handles word-order differences)."""
        import difflib

        sa = " ".join(sorted(a.split()))
        sb = " ".join(sorted(b.split()))
        return difflib.SequenceMatcher(None, sa, sb).ratio()

    # ------------------------------------------------------------------ public
    def normalise(
        self,
        reported_label: str,
        jurisdiction: str,
        statement: str,
    ) -> NormalisationResult:
        """Normalise ``reported_label`` to a canonical IFRS name.

        Returns a :class:`NormalisationResult`. Confidence < REVIEW_THRESHOLD
        yields ``status="pending_review", canonical_ifrs=None``.
        """
        if not reported_label or not reported_label.strip():
            result = self._no_match(reported_label, jurisdiction, statement, "none")
            get_coverage_stats().record(via=result.via, status=result.status)
            return result
        jx = jurisdiction.upper().strip()
        stmt = statement.lower().strip()
        # 1. Deterministic (exact, folded) match scoped by jurisdiction+statement;
        #    then without a trailing acronym ("Betriebsergebnis (EBIT)").
        det = self._deterministic(reported_label, jx, stmt)
        if det is None:
            bare = _TRAILING_PAREN_RE.sub("", reported_label).strip()
            if bare and bare != reported_label.strip():
                det = self._deterministic(bare, jx, stmt)
        if det is not None:
            result = NormalisationResult(
                reported_label=reported_label,
                jurisdiction=jurisdiction,
                statement=statement,
                canonical_ifrs=det.canonical_ifrs,
                confidence=1.0,
                rule_id=det.rule_id,
                status="ok",
                via="deterministic",
                ifrs_mapping_version=self.ifrs_mapping_version,
            )
            get_coverage_stats().record(via=result.via, status=result.status)
            return result
        # 2. Fuzzy match against mappings (same jurisdiction+statement) then the
        #    canonical taxonomy.
        fuzzy = self._fuzzy(reported_label, jx, stmt)
        if fuzzy is not None and fuzzy[1] >= FUZZY_ACCEPT_RATIO:
            canonical, confidence, rule_id = fuzzy
            result = self._finish(
                reported_label, jurisdiction, statement, canonical, confidence, rule_id, "fuzzy"
            )
            get_coverage_stats().record(via=result.via, status=result.status)
            return result
        # 3. LLM fallback.
        llm = self._llm(reported_label, jurisdiction, statement)
        if llm is not None and llm[0] is not None:
            llm_canonical, llm_confidence = llm
            assert llm_canonical is not None  # guarded above
            result = self._finish(
                reported_label,
                jurisdiction,
                statement,
                llm_canonical,
                llm_confidence,
                None,
                "llm",
            )
            get_coverage_stats().record(via=result.via, status=result.status)
            return result
        if fuzzy is not None and fuzzy[1] >= FUZZY_MIN_RATIO:
            # A near miss is recorded for review, never used as the mapping.
            result = NormalisationResult(
                reported_label=reported_label,
                jurisdiction=jurisdiction,
                statement=statement,
                canonical_ifrs=None,
                confidence=fuzzy[1],
                rule_id=fuzzy[2],
                status="pending_review",
                via="fuzzy",
                ifrs_mapping_version=self.ifrs_mapping_version,
            )
            get_coverage_stats().record(via=result.via, status=result.status)
            return result
        result = self._no_match(reported_label, jurisdiction, statement, "none")
        get_coverage_stats().record(via=result.via, status=result.status)
        return result

    # ------------------------------------------------------------------ stages
    def _deterministic(self, label: str, jx: str, stmt: str) -> _Mapping | None:
        """Exact folded match: scoped (jx+statement), then jx, then any jurisdiction."""
        folded = self._fold(label)
        compact = self._compact(folded)
        # The last two keys ignore spaces/punctuation: OCR often drops spaces
        # ("Otheroperatingexpenses").
        for key in (
            (jx, stmt, folded),
            (jx, folded),
            (folded,),
            ("~", stmt, compact),
            ("~", compact),
        ):
            hit = self._by_scope.get(key)
            if hit is not None:
                return hit
        return None

    def _fuzzy(self, label: str, jx: str, stmt: str) -> tuple[str, float, str | None] | None:
        folded = self._fold(label)
        best: tuple[str, float, str | None] | None = None
        # Scope to jurisdiction+statement, then relax.
        scopes = [
            ((f, m) for f, m in self._folded if m.jurisdiction == jx and m.statement == stmt),
            ((f, m) for f, m in self._folded if m.jurisdiction == jx),
            iter(self._folded),
        ]
        for scope in scopes:
            for mapped, m in scope:
                if self._opposed(folded, mapped):
                    continue
                r = self._ratio(folded, mapped)
                if best is None or r > best[1]:
                    best = (m.canonical_ifrs, r, m.rule_id)
            if best is not None and best[1] >= 0.85:
                break
        # Also fuzzy against the canonical names themselves (handles labels
        # that already use the canonical English term but in a different case).
        for name in self._canonical_names:
            if self._opposed(folded, self._fold(name)):
                continue
            r = self._ratio(folded, self._fold(name))
            if best is None or r > best[1]:
                best = (name, r, None)
        return best

    def _llm(
        self, label: str, jurisdiction: str, statement: str
    ) -> tuple[str | None, float] | None:
        """LLM fallback via fany_llm (fast_extract).

        The LLM is asked to return ``CANONICAL=<name>;CONF=<0-1>``. We parse
        defensively; any parse failure is treated as no match. The LLM client
        is injected so tests stay hermetic.
        """
        if self.llm_fallback is None:
            return None
        try:
            # The full vocabulary (~120 names) fits easily; truncating it hid
            # most canonicals from the model (REVIEW_OPUS_OCT C4).
            choices = ", ".join(self._canonical_names)
            prompt = (
                f"Map this reported financial line-item label to one canonical "
                f"IFRS name from this list: {choices}.\n"
                f"Reported label: {label!r}\n"
                f"Jurisdiction: {jurisdiction}  Statement: {statement}\n"
                f"Reply ONLY in the form: CANONICAL=<name>;CONF=<0.0-1.0>\n"
                f"If none fit, reply: CANONICAL=NONE;CONF=0.0"
            )
            messages = [{"role": "user", "content": prompt}]
            raw = self.llm_fallback("fast_extract", messages)
            return self._parse_llm(str(raw))
        except Exception as exc:
            log.warning("LLM IFRS fallback failed: %s", exc)
            return None

    @staticmethod
    def _parse_llm(raw: str) -> tuple[str | None, float] | None:
        """Parse ``CANONICAL=<name>;CONF=<0-1>`` defensively."""
        text = raw.strip()
        canonical: str | None = None
        conf = 0.0
        for part in text.replace("\n", ";").split(";"):
            if "=" not in part:
                continue
            key, _, val = part.partition("=")
            key = key.strip().upper()
            val = val.strip()
            if key == "CANONICAL":
                canonical = None if val.upper() == "NONE" else val
            elif key == "CONF":
                try:
                    conf = max(0.0, min(1.0, float(val)))
                except ValueError:
                    conf = 0.0
        if canonical is None:
            return None
        return canonical, conf

    # ------------------------------------------------------------------ finish
    def _finish(
        self,
        label: str,
        jurisdiction: str,
        statement: str,
        canonical: str,
        confidence: float,
        rule_id: str | None,
        via: str,
    ) -> NormalisationResult:
        status = "ok" if confidence >= REVIEW_THRESHOLD else "pending_review"
        return NormalisationResult(
            reported_label=label,
            jurisdiction=jurisdiction,
            statement=statement,
            canonical_ifrs=canonical if status == "ok" else None,
            confidence=confidence,
            rule_id=rule_id,
            status=status,
            via=via,
            ifrs_mapping_version=self.ifrs_mapping_version,
        )

    def _no_match(
        self, label: str, jurisdiction: str, statement: str, via: str
    ) -> NormalisationResult:
        return NormalisationResult(
            reported_label=label,
            jurisdiction=jurisdiction,
            statement=statement,
            canonical_ifrs=None,
            confidence=0.0,
            rule_id=None,
            status="pending_review",
            via=via,
            ifrs_mapping_version=self.ifrs_mapping_version,
        )
