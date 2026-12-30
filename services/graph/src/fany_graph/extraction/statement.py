"""Statement parser (AGENTS_03, rewritten for REVIEW_OPUS_OCT C3).

Extracts balance sheet, P&L and cash-flow line items from the Docling JSON
emitted by AGENTS_01::

    {
      "text_blocks": [{"text": str, "page": int, "bbox": [..]}],
      "tables":       [{"rows": [[str,...],...], "page": int, "caption": str|None}],
      "kind": str, "extra": {"fiscal_year": "2018", ...}, ...
    }

What a real annual-report table looks like, and how each part is read:

* **Header row(s)** carry the periods (``2018 | 2017``, ``FY2018``,
  ``31.12.2018``, ``2017/18``, ``Q3 2018``) and often a ``Note`` column and the
  scale (``in EUR m``, ``TEUR``, ``€'000``). Columns are mapped to periods from
  the header; ``Note``/``Anhang``/``Annexe`` columns are skipped. Without a
  header, the first value column is the document's fiscal year and each next
  one a year earlier; a leading column of small note references is skipped.
* **Numbers** are locale-aware: a separator followed by exactly three digits
  is a thousands separator (``2.016.190``, ``2,016,190``, ``1.234``), the other
  one is the decimal (``1.750,3``); spaces/apostrophes group thousands;
  ``(1,234)`` and a trailing minus are negative; ``–``/``-`` alone is zero.
* **Scale** (caption, header or cell) is applied so values are stored in units.
* **Statement kind** comes from the caption, else the header, else a vote over
  the row labels (a caption-less balance sheet is no longer labelled P&L).

One line item is emitted per (label, primary period) a document reports. The
comparative columns ride along as ``extra.prior_value`` / ``extra.prior_period``
/ ``extra.comparatives`` so a single annual report supports growth, DSO-trend
and divergence checks, while two consecutive reports never double-count the
year they share. Expense values follow the sign convention in
:mod:`fany_config.financials` (expenses negative).
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from fany_config.financials import signed_value

from fany_graph.extraction.models import (
    ExtractedLineItem,
    ExtractionOutput,
    Provenance,
)
from fany_graph.ifrs import IFRSNormaliser

log = logging.getLogger("fany_graph.extraction.statement")

#: Caption/header keywords -> statement kind.
_CAPTION_KIND: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"cash\s*flows?|kapitalfluss|geldfluss|tr[eé]sorerie|kasstroom|kasstromen",
            re.I,
        ),
        "cf",
    ),
    (
        re.compile(
            r"balance\s+sheet|financial\s+position|bilan|bilanz|balans|"
            r"situation\s+financi[eè]re|vermögenslage|equity\s+and\s+liabilities|"
            r"^\s*(?:assets|aktiva|passiva|actif|passif)\s*$",
            re.I,
        ),
        "bs",
    ),
    (
        re.compile(
            r"profit\s+(?:and|&|or)\s+loss|income\s+statement|comprehensive\s+income|"
            r"statement\s+of\s+(?:operations|earnings)|gewinn-?\s*und\s+verlust|"
            r"gesamtergebnis|r[eé]sultat|winst-?\s*en\s+verlies|resultatenrekening",
            re.I,
        ),
        "pl",
    ),
]

#: Row-label keywords that vote for a statement kind when there is no caption.
_LABEL_VOTES: dict[str, tuple[str, ...]] = {
    "bs": (
        "assets",
        "liabilities",
        "equity",
        "receivable",
        "inventor",
        "goodwill",
        "payable",
        "provision",
        "aktiva",
        "passiva",
        "eigenkapital",
        "forderungen",
        "vorräte",
        "verbindlichkeiten",
        "rückstellungen",
        "actif",
        "passif",
        "capitaux propres",
        "créances",
        "stocks",
        "dettes",
        "activa",
        "eigen vermogen",
        "vorderingen",
        "voorraden",
        "schulden",
    ),
    "pl": (
        "revenue",
        "sales",
        "turnover",
        "expense",
        "cost of",
        "profit",
        "income tax",
        "ebit",
        "umsatz",
        "erlöse",
        "aufwand",
        "ergebnis",
        "jahresüberschuss",
        "chiffre d'affaires",
        "charges",
        "résultat",
        "produits",
        "omzet",
        "kosten",
        "opbrengsten",
        "winst",
    ),
    "cf": (
        "cash flow",
        "cashflow",
        "operating activities",
        "investing activities",
        "financing activities",
        "mittelzufluss",
        "mittelabfluss",
        "flux de trésorerie",
        "kasstroom",
        "dividends paid",
        "change in",
        "changes in",
        "increase in",
        "decrease in",
        "proceeds from",
        "payments for",
        "purchase of",
        "repayment",
        "veränderung",
        "einzahlung",
        "auszahlung",
        "variation",
        "encaissement",
        "décaissement",
        "toename",
        "afname",
    ),
}

#: A single row like this makes a table a cash-flow statement, whatever else
#: it lists ("Change in receivables" would otherwise vote balance sheet).
_CF_ANCHORS: tuple[str, ...] = (
    "cash flow from",
    "cash flows from",
    "cashflow aus",
    "flux de trésorerie",
    "net cash from",
    "net cash used",
    "kasstroom uit",
)

#: Scale markers -> multiplier (checked largest first).
_SCALES: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"\b(?:bn|billions?|mrd\.?|milliards?|miljard)\b", re.I), 1e9),
    (
        re.compile(
            r"(?:\b(?:eur|usd|gbp|chf)\s*m\b|[€$£]\s*m\b|\bm\s*[€$£]|\bm(?:eur|usd)\b|"
            r"\bmillions?\b|\bmiljoen\b|\bmio\.?(?!\w)|\bmn\b|\bmln\b|\bin\s+m\b|\d\s*m\b)",
            re.I,
        ),
        1e6,
    ),
    (
        re.compile(
            r"(?:\bteur\b|\bt€|\bk€|\bkeur\b|\b(?:eur|€)\s*k\b|\btsd\.?(?!\w)|\bthousands?\b|"
            r"\bmilliers\b|[€$£]\s*'?000\b|\b(?:eur|usd|gbp)\s*'?000\b|\b000s\b|"
            r"x\s*1[.,]000\b|\bduizend(?:en)?\b|\btausend\b)",
            re.I,
        ),
        1e3,
    ),
]

_CURRENCIES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\busd\b|us\$|\$", re.I), "USD"),
    (re.compile(r"\bgbp\b|£", re.I), "GBP"),
    (re.compile(r"\bchf\b", re.I), "CHF"),
    (re.compile(r"eur|€", re.I), "EUR"),
]

_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?:\s*/\s*((?:19|20)?\d{2}))?(?!\d)")
_FY_SHORT_RE = re.compile(r"\b(?:FY|GJ|EX)\s*'?(\d{2})\b", re.I)
_SUBPERIOD_RE = re.compile(r"\b(?:([QH])\s*([1-4])|([1-4])\s*([QH]))\b", re.I)
_NOTE_HEADER_RE = re.compile(
    r"^(?:notes?|note\s*n[°o]?|anm(?:erkung)?\.?|anhang|annexe|toelichting|ref\.?|tz\.?|nr\.?)$",
    re.I,
)
_NOTE_REF_RE = re.compile(r"^\(?\d{1,2}(?:\.\d{1,2})?[a-z]?\)?$")
# "3. Trade receivables", "a) Goodwill", "II. Current assets" — and the OCR'd
# "3.Tradereceivables" with the space gone.
_ENUM_PREFIX_RE = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-z][.)]|[IVX]{1,4}\.)\s*(?=[^\W\d_])", re.I)
_FOOTNOTE_MARK_RE = re.compile(r"[\s*†‡¹²³⁴⁵⁶⁷⁸⁹⁰]+$")
_LEADING_MARK_RE = re.compile(r"^[*†‡]+\s*")
_DASHES = frozenset({"-", "–", "—", "−", "‒", "--"})
_UNIT_TOKENS_RE = re.compile(
    r"(?i)\b(?:eur|usd|gbp|chf|teur|keur|tsd|mio|mrd|bn|mn|mln)\b\.?|[€$£¥]|\bk(?=€)|\bt(?=€)|"
    r"(?<=\d)\s*[mk]\b|\b[mk]\b"
)


# --------------------------------------------------------------------------- cells


def parse_amount(raw: Any) -> float | None:
    """Parse one statement cell into a float (sign applied, scale *not* applied).

    Returns ``None`` for text, percentages and empty cells; a lone dash is 0.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    for space in (" ", " ", " "):
        text = text.replace(space, " ")
    if not text:
        return None
    if text in _DASHES:
        return 0.0
    text = _FOOTNOTE_MARK_RE.sub("", _LEADING_MARK_RE.sub("", text))
    if text.endswith("%"):
        return None
    negative = False
    text = _UNIT_TOKENS_RE.sub("", text).strip()
    for dash in ("−", "–", "—"):
        text = text.replace(dash, "-")
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1].strip()
    if text.startswith("-"):
        negative, text = not negative, text[1:].strip()
    elif text.endswith("-"):  # German trailing minus: "1.234-"
        negative, text = True, text[:-1].strip()
    text = text.lstrip("+").strip()
    if not re.fullmatch(r"\d[\d.,' ]*", text):
        return None
    if re.search(r"[ ']", text):
        if re.fullmatch(r"\d{1,3}(?:[ ']\d{3})+(?:[.,]\d+)?", text):
            text = re.sub(r"[ ']", "", text)
        else:
            # A glyph gap inside one number ("33.46 2" for 33.462) is
            # accepted only if the rejoined digits form a grouped number.
            joined = text.replace(" ", "")
            if not re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", joined):
                return None
            text = joined
    if "." in text and "," in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        text = text.replace(thousands, "").replace(decimal, ".")
    elif "." in text or "," in text:
        sep = "," if "," in text else "."
        parts = text.split(sep)
        if len(parts) > 2:
            if not all(len(p) == 3 for p in parts[1:]):
                return None
            text = "".join(parts)
        elif len(parts[1]) == 3 and parts[0] not in ("", "0"):
            text = "".join(parts)  # "1.234" / "2,016" -> thousands separator
        else:
            text = f"{parts[0] or '0'}.{parts[1]}"
    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


def scale_of(text: str | None) -> float | None:
    """The multiplier a caption/header/cell declares (``TEUR`` -> 1000), if any."""
    if not text:
        return None
    for pattern, factor in _SCALES:
        if pattern.search(text):
            return factor
    return None


def currency_of(text: str | None) -> str | None:
    if not text:
        return None
    for pattern, code in _CURRENCIES:
        if pattern.search(text):
            return code
    return None


def period_of(text: str | None) -> str | None:
    """Fiscal period named in a header cell: ``"2018"``, ``"2018-Q3"`` or None."""
    if not text:
        return None
    cell = str(text).strip()
    year: str | None = None
    match = _YEAR_RE.search(cell)
    if match:
        start, end = match.group(1), match.group(2)
        if end:  # "2017/18" or "2017/2018" -> the year the fiscal year ends in
            year = end if len(end) == 4 else start[:2] + end
        else:
            year = start
    else:
        short = _FY_SHORT_RE.search(cell)
        if short:
            year = f"20{short.group(1)}"
    if year is None:
        return None
    sub = _SUBPERIOD_RE.search(cell)
    if sub:
        kind = (sub.group(1) or sub.group(4)).upper()
        number = sub.group(2) or sub.group(3)
        return f"{year}-{kind}{number}"
    return year


def _previous(period: str | None) -> str | None:
    if not period or not period[:4].isdigit():
        return None
    return f"{int(period[:4]) - 1}{period[4:]}"


def _clean_label(raw: str) -> str:
    label = _ENUM_PREFIX_RE.sub("", raw)
    label = _FOOTNOTE_MARK_RE.sub("", label)
    return " ".join(label.split())


def _is_period_or_blank(cell: str) -> bool:
    return not cell or period_of(cell) is not None or parse_amount(cell) is None


# --------------------------------------------------------------------------- tables


@dataclass
class ParsedRow:
    """One statement row: label, primary-period value and comparatives (in units)."""

    label: str
    value: float
    period: str | None
    comparatives: dict[str, float] = field(default_factory=dict)
    prior_value: float | None = None
    prior_period: str | None = None


@dataclass
class ParsedTable:
    rows: list[ParsedRow]
    statement_kind: str
    scale: float
    currency: str | None
    period: str | None


def _caption_kind(text: str | None) -> str | None:
    for pattern, kind in _CAPTION_KIND:
        if pattern.search((text or "").strip()):
            return kind
    return None


def infer_statement_kind(
    doc_kind: str,
    caption: str | None,
    rows: list[list[str]] | None = None,
    *,
    header: str | None = None,
) -> str:
    """Statement kind: ``bs`` | ``pl`` | ``cf`` for primary statements, ``notes`` otherwise.

    A table titled with anything but a primary statement ("Goodwill", "Other
    operating expenses", "Revenues by operating segment") is a notes table:
    its lines repeat or break down statement lines, so they never feed the
    headline figures or an add-back. Untitled tables fall back to the header,
    then to a vote over the row labels.
    """
    kind = _caption_kind(caption)
    if kind:
        return kind
    title = (caption or "").strip()
    # "in kEUR" above a table is a unit line, not a title.
    if title and not (scale_of(title) and len(title.split()) <= 4):
        return "notes"
    kind = _caption_kind(header)
    if kind:
        return kind
    if rows:
        votes = {kind: 0 for kind in _LABEL_VOTES}
        for row in rows:
            label = str(row[0]).lower() if row else ""
            for kind, words in _LABEL_VOTES.items():
                votes[kind] += any(w in label for w in words)
            votes["cf"] += 5 * any(a in label for a in _CF_ANCHORS)
        best = max(votes, key=lambda k: votes[k])
        if votes[best] > 0:
            return best
    return "pl"


def _find_header(
    rows: list[list[str]],
) -> tuple[int, dict[int, str], set[int]]:
    """``(header_index, {column: period}, note_columns)``; index -1 when no header.

    The header is searched only above the first data row (a label followed by
    an amount), so a stray year row inside a table is never taken for it.
    """
    note_cols: set[int] = set()
    for idx, row in enumerate(rows[:6]):
        cells = [str(c).strip() for c in row]
        note_cols |= {j for j, c in enumerate(cells) if j > 0 and _NOTE_HEADER_RE.match(c)}
        periods = {j: p for j, c in enumerate(cells) if j > 0 and (p := period_of(c))}
        if periods and all(_is_period_or_blank(c) for c in cells[1:]):
            return idx, periods, note_cols
        if cells and cells[0] and parse_amount(cells[0]) is None:
            if any(parse_amount(c) is not None for c in cells[1:]) and not periods:
                break  # first data row reached
    return -1, {}, note_cols


def _note_columns(rows: list[list[str]]) -> set[int]:
    """Columns whose every non-empty cell is a note reference (``5``, ``5.1``, ``(12)``)."""
    width = max((len(r) for r in rows), default=0)
    out: set[int] = set()
    for j in range(1, width):
        column = [str(r[j]).strip() for r in rows if len(r) > j and str(r[j]).strip()]
        if not column or not all(_NOTE_REF_RE.match(c) for c in column):
            continue
        right_has_amounts = any(
            parse_amount(c) is not None and not _NOTE_REF_RE.match(str(c).strip())
            for r in rows
            for c in r[j + 1 :]
        )
        if right_has_amounts:
            out.add(j)
    return out


def _row_values(
    cells: list[str], start: int, skip: set[int], table_scale: float, *, guess_notes: bool = True
) -> list[tuple[int, float]]:
    """``[(column, value_in_units)]`` for the numeric cells of a row."""
    values: list[tuple[int, float]] = []
    for j in range(start, len(cells)):
        if j in skip:
            continue
        amount = parse_amount(cells[j])
        if amount is not None:
            values.append((j, amount * (scale_of(cells[j]) or table_scale)))
    # Without a header to place the columns, a leading small integer before
    # much larger figures is a note reference.
    if guess_notes and len(values) >= 2 and _NOTE_REF_RE.match(cells[values[0][0]].strip()):
        first, nxt = abs(values[0][1]), abs(values[1][1])
        if len(values) >= 3 or (first and nxt >= 1000 * first):
            values = values[1:]
    return values


_LETTERS_RE = re.compile(r"[^\W\d_]{2}")


def _split_side_by_side(grid: list[list[str]]) -> list[list[list[str]]]:
    """Split a two-block table (assets | liabilities printed side by side).

    The header then repeats its periods; the second block starts at the text
    column just before the repeated periods.
    """
    header_idx, col_periods, _ = _find_header(grid)
    if header_idx < 0 or len(col_periods) < 2:
        return [grid]
    cols = sorted(col_periods)
    first = col_periods[cols[0]]
    repeat = next((j for j in cols[1:] if col_periods[j] == first), None)
    if repeat is None:
        return [grid]
    data = grid[header_idx + 1 :]

    def text_cells(j: int) -> int:
        return sum(1 for r in data if len(r) > j and _LETTERS_RE.search(r[j]))

    last_block1 = max(j for j in cols if j < repeat)
    candidates = range(last_block1 + 1, repeat)
    split = max(candidates, key=text_cells, default=None)
    if split is None or text_cells(split) == 0:
        return [grid]
    return [[r[:split] for r in grid], [r[split:] for r in grid]]


def parse_table(
    rows: list[list[Any]],
    *,
    caption: str | None = None,
    doc_kind: str = "other",
    fiscal_year: str | None = None,
    default_scale: float | None = None,
) -> ParsedTable:
    """Parse one statement table into rows with per-period values in units."""
    grid = [[str(c).strip() if c is not None else "" for c in row] for row in rows if row]
    blocks = [
        _parse_grid(block, caption, doc_kind, fiscal_year, default_scale)
        for block in _split_side_by_side(grid)
    ]
    head = blocks[0]
    return ParsedTable(
        rows=[row for block in blocks for row in block.rows],
        statement_kind=head.statement_kind,
        scale=head.scale,
        currency=head.currency,
        period=head.period,
    )


def _parse_grid(
    grid: list[list[str]],
    caption: str | None,
    doc_kind: str,
    fiscal_year: str | None,
    default_scale: float | None,
) -> ParsedTable:
    header_idx, col_periods, note_cols = _find_header(grid)
    header_text = " ".join(" ".join(r) for r in grid[: header_idx + 1]) if header_idx >= 0 else ""
    first_cells = " ".join(r[0] for r in grid[:3] if r)
    context = " ".join(filter(None, [caption, header_text, first_cells]))
    scale = scale_of(context) or default_scale or 1.0
    currency = currency_of(context)
    data_rows = grid[header_idx + 1 :]
    note_cols |= _note_columns(data_rows)
    for j in note_cols:
        col_periods.pop(j, None)
    if fiscal_year is None and caption:
        fiscal_year = period_of(caption)
    kind = infer_statement_kind(doc_kind, caption, data_rows, header=header_text)

    primary_col = max(col_periods, key=lambda j: col_periods[j]) if col_periods else None
    parsed: list[ParsedRow] = []
    period: str | None
    comparatives: dict[str, float]
    for cells in data_rows:
        # The label is the first cell with words: some cash-flow statements
        # print a sign column ("+", "-(+)") before it.
        label_idx = next((i for i, c in enumerate(cells) if _LETTERS_RE.search(c)), None)
        if label_idx is None or parse_amount(cells[label_idx]) is not None:
            continue
        label = _clean_label(cells[label_idx])
        if not label or period_of(label) == label:
            continue
        values = _row_values(cells, label_idx + 1, note_cols, scale, guess_notes=not col_periods)
        if not values:
            continue
        if primary_col is not None:
            by_col = dict(values)
            if primary_col not in by_col:
                continue
            value, period = by_col[primary_col], col_periods[primary_col]
            comparatives = {
                col_periods[j]: v for j, v in values if j in col_periods and j != primary_col
            }
        else:
            value, period = values[0][1], fiscal_year
            comparatives = {}
            for offset, (_, v) in enumerate(values[1:], start=1):
                key = f"{int(period[:4]) - offset}{period[4:]}" if period else f"prior_{offset}"
                comparatives[key] = v
        prior_period = _previous(period)
        if prior_period not in comparatives:
            prior_period = next(iter(comparatives), None)
        parsed.append(
            ParsedRow(
                label=label,
                value=value,
                period=period,
                comparatives=comparatives,
                prior_value=comparatives.get(prior_period) if prior_period else None,
                prior_period=prior_period if prior_period and prior_period[:1].isdigit() else None,
            )
        )
    period = col_periods.get(primary_col) if primary_col is not None else fiscal_year
    return ParsedTable(
        rows=parsed, statement_kind=kind, scale=scale, currency=currency, period=period
    )


def parse_line_item_pairs(rows: list[list[str]]) -> list[tuple[str, float | None]]:
    """``(label, primary value)`` pairs from a statement table (convenience view)."""
    return [(r.label, r.value) for r in parse_table(rows).rows]


_YEAR_TOKEN = re.compile(r"^(?:19|20)\d{2}$")
_AMOUNT_TOKEN = re.compile(r"^\(?-?\d[\d.,']*\)?$")


def _segment_amounts(tokens: list[str], count: int) -> list[str] | None:
    """Split numeric tokens into exactly ``count`` amounts.

    Flattened text loses column alignment, and French thousands use a
    space (``38 400``), so one amount may span several tokens: a head
    token (1-3 integer digits, optional sign/decimal) followed by any
    number of exact 3-digit thousands groups. Returns the joined amount
    strings, or None when no exact segmentation exists.
    """
    if count <= 0 or len(tokens) < count:
        return None
    # DP over (token index, amounts left); prefer fewer groups per amount
    # only when forced -- exact cover is what matters.
    memo: dict[tuple[int, int], list[str] | None] = {}

    def rec(i: int, left: int) -> list[str] | None:
        if left == 0:
            return [] if i == len(tokens) else None
        if i >= len(tokens):
            return None
        key = (i, left)
        if key in memo:
            return memo[key]
        out: list[str] | None = None
        head = tokens[i].strip("()")
        int_part = re.split(r"[.,]", head.lstrip("-"))[0]
        if int_part.isdigit() and len(int_part) <= 3:
            j = i + 1
            while True:
                rest = rec(j, left - 1)
                if rest is not None:
                    out = [" ".join(tokens[i:j]), *rest]
                    break
                if j < len(tokens) and re.fullmatch(r"\d{3}", tokens[j]):
                    j += 1
                else:
                    break
        memo[key] = out
        return out

    return rec(0, count)


def _flat_text_tables(text: str, page: int) -> list[dict[str, Any]]:
    """Tables from a flattened text block (Docling paragraph shape).

    Live Docling joins a borderless statement into one paragraph block:
    single spaces everywhere, no line breaks, no column alignment
    (``... 2022 2023 2024 Chiffre d'affaires net 38 400 42 100 ...``),
    so the aligned-line fallback sees one giant line and yields nothing.
    Anchor on a run of >=2 bare year tokens (the header), then read
    ``label + exactly len(years) amounts`` repeatedly until a label or
    amount run no longer fits (notes prose ends the table).
    """
    tokens = text.split()
    tables: list[dict[str, Any]] = []
    i = 0
    while i < len(tokens):
        if not _YEAR_TOKEN.match(tokens[i]):
            i += 1
            continue
        j = i
        while j < len(tokens) and _YEAR_TOKEN.match(tokens[j]):
            j += 1
        years = tokens[i:j]
        if len(years) < 2 or len(set(years)) != len(years):
            i = j
            continue
        caption = " ".join(tokens[max(0, i - 12) : i]) or None
        rows: list[list[str]] = [["", *years]]
        k = j
        while k < len(tokens):
            label_tokens: list[str] = []
            while k < len(tokens) and not _AMOUNT_TOKEN.match(tokens[k]) and len(label_tokens) < 8:
                label_tokens.append(tokens[k])
                k += 1
            numeric: list[str] = []
            while (
                k < len(tokens)
                and _AMOUNT_TOKEN.match(tokens[k])
                and not (_YEAR_TOKEN.match(tokens[k]) and numeric)
            ):
                numeric.append(tokens[k])
                k += 1
            amounts = _segment_amounts(numeric, len(years)) if numeric else None
            label = " ".join(label_tokens).strip(" :")
            if amounts is None or not label or not _LETTERS_RE.search(label) or label.endswith("."):
                break
            rows.append([label, *amounts])
        if len(rows) >= 3:  # header + at least two data rows
            tables.append({"rows": rows, "page": page, "caption": caption})
            i = k
        else:
            i = j
    return tables


def _text_tables(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Synthesise tables from aligned text lines (no Docling table detected).

    Borderless statements (plain-text PDFs, pypdf fallback, OCR text) carry
    rows as ``label<2+ spaces>value<2+ spaces>value`` lines. Group consecutive
    such lines per page, keeping the preceding heading as caption, so the
    regular table parser (periods, scale, sign) applies unchanged. Only used
    when real tables yielded no rows, so table-ful documents are unaffected.
    """
    tables: list[dict[str, Any]] = []
    for block in payload.get("text_blocks") or []:
        if not isinstance(block, dict):
            continue
        page = int(block.get("page") or 1)
        rows: list[list[str]] = []
        caption: str | None = None
        pending_caption: str | None = None

        def flush(page: int = page) -> None:
            nonlocal rows, caption
            data = [r for r in rows if len(r) > 1 and _LETTERS_RE.search(r[0])]
            if len(data) >= 2:
                tables.append({"rows": rows, "page": page, "caption": caption})
            rows, caption = [], None

        for line in str(block.get("text") or "").splitlines():
            cells = [c.strip() for c in re.split(r"\t|\s{2,}", line.strip()) if c.strip()]
            is_header = len(cells) >= 2 and all(period_of(c) for c in cells)
            is_data = (
                len(cells) >= 3
                and _LETTERS_RE.search(cells[0]) is not None
                and parse_amount(cells[0]) is None
                and sum(parse_amount(c) is not None for c in cells[1:]) >= 2
            )
            if is_header:
                flush()
                caption = pending_caption
                rows = [["", *cells]]
            elif is_data:
                if not rows:
                    caption = pending_caption
                rows.append(cells)
            else:
                flush()
                if line.strip():
                    pending_caption = line.strip()
        before = len(tables)
        flush()
        if len(tables) == before:
            tables.extend(_flat_text_tables(str(block.get("text") or ""), page))
    return tables


def parse_document_tables(payload: dict[str, Any]) -> list[tuple[int, ParsedTable]]:
    """Parse every table of one document, using what the document says around them.

    * A table without a caption takes its page's title ("Consolidated cash
      flow statement" is often a text line above the table, and OCR'd pages
      have no captions at all).
    * A table without a scale marker takes its page's scale line
      ("x € miljoen", "(in duizenden euro)" printed above the table).
    * A table whose header lost its years ("31 december") takes the
      document's period: the fiscal year in the payload, else the period most
      of the document's other tables report.
    """
    titles: dict[int, str] = {}
    scales: dict[int, float] = {}
    for block in payload.get("text_blocks") or []:
        text = str(block.get("text") or "").strip()
        page_no = int(block.get("page") or 0)
        if len(text) < 90 and page_no not in titles and _caption_kind(text):
            titles[page_no] = text
        if len(text) < 40 and page_no not in scales and (factor := scale_of(text)):
            scales[page_no] = factor
    raw_extra = payload.get("extra")
    extra: dict[str, Any] = raw_extra if isinstance(raw_extra, dict) else {}
    fiscal_year = str(extra["fiscal_year"]) if extra.get("fiscal_year") else None
    doc_kind = str(payload.get("kind") or "other")

    def parse(table: dict[str, Any], year: str | None) -> ParsedTable:
        page = int(table.get("page") or 1)
        return parse_table(
            table.get("rows") or [],
            caption=table.get("caption") or titles.get(page),
            doc_kind=doc_kind,
            fiscal_year=year,
            default_scale=scales.get(page),
        )

    tables = [t for t in payload.get("tables") or [] if isinstance(t, dict)]
    parsed = [parse(t, fiscal_year) for t in tables]
    if not any(p.rows for p in parsed):
        # No table structure survived extraction (borderless/text PDF):
        # fall back to aligned text lines rather than emitting zero
        # LineItems for a document that plainly contains statements.
        text_tables = _text_tables(payload)
        if text_tables:
            log.info(
                "statement parser: no table rows, text-line fallback found %d table(s)",
                len(text_tables),
            )
            tables = text_tables
            parsed = [parse(t, fiscal_year) for t in tables]
    periods = Counter(p.period for p in parsed if p.period and p.rows)
    doc_period = fiscal_year or (periods.most_common(1)[0][0] if periods else None)
    if doc_period:
        parsed = [
            p if p.period else parse(t, doc_period) for t, p in zip(tables, parsed, strict=True)
        ]
    return [(int(t.get("page") or 1), p) for t, p in zip(tables, parsed, strict=True)]


def parse_statement(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    deal_id: str | None,
    jurisdiction: str,
    ifrs: IFRSNormaliser,
) -> list[ExtractedLineItem]:
    """Parse statement tables into IFRS-normalised, period-stamped line items."""
    items: list[ExtractedLineItem] = []
    for page, parsed in parse_document_tables(payload):
        for row in parsed.rows:
            result = ifrs.normalise(row.label, jurisdiction, parsed.statement_kind)
            canonical = result.canonical_ifrs
            item_extra: dict[str, Any] = {"scale": parsed.scale}
            if row.prior_value is not None:
                item_extra["prior_value"] = signed_value(canonical, row.prior_value)
                item_extra["prior_period"] = row.prior_period
            if row.comparatives:
                item_extra["comparatives"] = {
                    p: signed_value(canonical, v) for p, v in row.comparatives.items()
                }
            items.append(
                ExtractedLineItem(
                    reported_label=row.label,
                    canonical_ifrs=canonical,
                    ifrs_confidence=result.confidence,
                    ifrs_rule_id=result.rule_id,
                    ifrs_status=result.status,
                    ifrs_via=result.via,
                    value=signed_value(canonical, row.value),
                    currency=parsed.currency or "EUR",
                    statement_kind=parsed.statement_kind,
                    jurisdiction=jurisdiction,
                    provenance=Provenance(source_document_ulid=document_ulid, page=page),
                    period=row.period,
                    extra=item_extra,
                )
            )
    return items


def to_extraction_output(
    payload: dict[str, Any],
    *,
    document_ulid: str,
    deal_id: str | None,
    jurisdiction: str,
    ifrs: IFRSNormaliser,
) -> ExtractionOutput:
    """Build an :class:`ExtractionOutput` from a Docling payload + IFRS service."""
    line_items = parse_statement(
        payload,
        document_ulid=document_ulid,
        deal_id=deal_id,
        jurisdiction=jurisdiction,
        ifrs=ifrs,
    )
    statement_kind = infer_statement_kind(str(payload.get("kind") or "other"), None)
    return ExtractionOutput(
        document_ulid=document_ulid,
        deal_id=deal_id,
        kind=str(payload.get("kind") or "other"),
        jurisdiction=jurisdiction,
        statement_kind=statement_kind,
        line_items=line_items,
    )
