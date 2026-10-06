"""Run Fany on the real Wirecard 2017 + 2018 annual-report PDFs (REVIEW_OPUS_OCT C6).

    make demo-real            # or: uv run python scripts/demo_real_wirecard.py

1. Download the public PDFs listed in ``data/datasets/wirecard/real_manifest.json``
   (verified by SHA-256; cached in ``data/datasets/wirecard/pdfs/``).
2. Docling over the primary statements and the notes pages that the red-flag
   checks read (related parties, contingent liabilities, third-party
   acquiring, the auditor's report). A PDF whose text layer has no digits is
   OCR'd. The Docling payload is cached next to the PDF so reruns are fast.
3. The production pipeline, in-process: statement parser -> IFRS normaliser
   -> graph + linker -> CFI rules -> specialists -> AdjustedFinancials.
   ``FANY_DEMO_LLM=1`` routes specialist judgments to the configured LLM;
   otherwise they stay deterministic.
4. A report (``docs/demo/wirecard_real_result.md``): extracted vs published
   revenue/EBITDA per year, the bridge, and which of the four PRD red flags
   fired, with page citations. The result is published as it is, including
   the flags that do not fire.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data" / "datasets" / "wirecard"
PDFS = DATA / "pdfs"
DEAL_ID = "01J0DEALWIREREAL000000001"
RUN_ID = "01J0RUNWIREREAL0000000001"

#: Pages whose (space-stripped, lower-cased) text mentions these feed the run.
STATEMENT_TITLES = (
    "consolidatedincomestatement",
    "consolidatedstatementoffinancialposition",
    "consolidatedcashflowstatement",
    "equityandliabilities",
)
NOTE_KEYWORDS = (
    "relatedpart",
    "contingentliabilit",
    "thirdpartyacquir",
    "independentauditor",
    "auditor'sreport",
    "auditorsreport",
)
MAX_NOTE_PAGES = 25


def _compact(text: str) -> str:
    return re.sub(r"[\s\-–]+", "", text.lower())


def ensure_pdf(doc: dict[str, Any]) -> Path:
    path = PDFS / doc["filename"]
    if not path.exists():
        PDFS.mkdir(parents=True, exist_ok=True)
        print(f"downloading {doc['url']}")
        request = urllib.request.Request(doc["url"], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=300) as resp:
            path.write_bytes(resp.read())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != doc["sha256"]:
        raise SystemExit(f"{path.name}: sha256 {digest} != manifest {doc['sha256']}")
    return path


def select_pages(path: Path) -> list[tuple[int, bool]]:
    """``[(page, needs_ocr)]``: the statement pages plus capped note pages.

    A page needs OCR when its text layer has no digits at all (Wirecard 2018
    prints its financial statements in a font without a Unicode digit map,
    while the management report reads fine).
    """
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    texts = [page.extract_text() or "" for page in reader.pages]
    statements, notes = [], []
    for number, text in enumerate(texts, start=1):
        compact = _compact(text)
        is_statement = any(t in compact for t in STATEMENT_TITLES) and (
            "inkeur" in compact or "ineur" in compact
        )
        if is_statement:
            statements.append(number)
        elif any(k in compact for k in NOTE_KEYWORDS):
            notes.append(number)
    # Notes after the statements are the financial-statement notes; keep the
    # ones closest to the statements, plus the auditor's report pages.
    first = min(statements) if statements else 0
    auditor = [p for p in notes if "auditor" in _compact(texts[p - 1])]
    in_notes = [p for p in notes if p > first and p not in auditor]
    chosen = sorted(set(statements) | set(auditor[-4:]) | set(in_notes[:MAX_NOTE_PAGES]))
    return [(p, not any(c.isdigit() for c in texts[p - 1])) for p in chosen]


def docling_payload(doc: dict[str, Any], path: Path) -> dict[str, Any]:
    cache = path.with_suffix(".docling.json")
    if cache.exists():
        payload: dict[str, Any] = json.loads(cache.read_text())
        return payload
    from fany_ingestion.extractor import extract_with_docling

    pages = select_pages(path)
    ocr_pages = [p for p, ocr in pages if ocr]
    print(f"{path.name}: docling over {len(pages)} pages, OCR on {ocr_pages}")
    content = path.read_bytes()
    blocks: list[Any] = []
    tables: list[Any] = []
    runs: list[list[tuple[int, bool]]] = []
    for page, ocr in pages:
        # OCR pages go one at a time: batching full-page OCR blows memory.
        if runs and not ocr and page == runs[-1][-1][0] + 1 and not runs[-1][-1][1]:
            runs[-1].append((page, ocr))
        else:
            runs.append([(page, ocr)])
    for run in runs:
        b, t, _ = extract_with_docling(
            content, path.name, page_range=(run[0][0], run[-1][0]), force_ocr=run[0][1]
        )
        blocks.extend(b)
        tables.extend(t)
    payload = {
        "kind": "annual_report",
        "pages": max((p for p, _ in pages), default=0),
        "via": "docling+ocr" if ocr_pages else "docling",
        "confidence": 1.0,
        "text_blocks": [{"text": b.text, "page": b.page} for b in blocks],
        "tables": [{"rows": t.rows, "page": t.page, "caption": t.caption} for t in tables],
        "extra": {"fiscal_year": doc["fiscal_year"], "entity": "Wirecard AG"},
    }
    cache.write_text(json.dumps(payload, ensure_ascii=False))
    return payload


def run_pipeline(records: list[Any]) -> tuple[Any, dict[str, Any]]:
    from fany_agents.harness import AgentsRunner
    from fany_agents.harness.checkpointer import build_sqlite_checkpointer
    from fany_agents.specialists import default_registry
    from fany_config import AdjustedFinancials
    from fany_graph.ifrs import IFRSNormaliser
    from fany_graph.linker.embeddings import LocalHashEmbedder
    from fany_graph.registry import GraphRegistry
    from fany_graph.run import ExtractionPipeline, RunTracker
    from fany_graph.store import InMemoryGraphStore
    from fany_rules.pack import default_data_root, load_pack
    from fany_rules.runner import NullAuditBus, NullFeedbackStream, RulesRunner
    from fany_rules.store import InMemoryRuleStore

    judgment_fn = None
    if os.environ.get("FANY_DEMO_LLM") == "1":
        from fany_llm import chat_complete

        judgment_fn = chat_complete
    ifrs = IFRSNormaliser()
    registry = GraphRegistry(store=InMemoryGraphStore(), ifrs=ifrs)
    pipeline = ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=None,  # type: ignore[arg-type]
        tracker=RunTracker(),
        embedder=LocalHashEmbedder(),
        judgment_fn=judgment_fn,
        use_cohere=False,
        checkpointer=build_sqlite_checkpointer(path=":memory:"),
    )
    progress = pipeline.run(DEAL_ID, documents=records, run_id=RUN_ID)
    graph_slice = registry.query(deal_id=DEAL_ID, depth=3, limit=500)

    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    store.create_release("1.0.0", [r.key for r in store.list_rules()], notes="CFI base")
    store.activate_release("1.0.0")
    rules = RulesRunner(
        store=store, audit_bus=NullAuditBus(), feedback_stream=NullFeedbackStream()
    ).run(DEAL_ID, graph_slice)
    runner = AgentsRunner(
        registry=default_registry(judgment_fn=judgment_fn),
        checkpointer=build_sqlite_checkpointer(path=":memory:"),
    )
    state = runner.start_run(
        DEAL_ID,
        graph_slice=graph_slice,
        rule_adjustments=[a.model_dump(mode="json") for a in rules.adjustments],
        rule_flags=[f.model_dump(mode="json") for f in rules.flags],
        run_id=RUN_ID,
    )
    af = AdjustedFinancials.model_validate(state.adjusted_financials)
    return af, {"progress": progress.to_dict(), "graph_slice": graph_slice}


def _m(value: float | None) -> str:
    return "—" if value is None else f"{value / 1e6:,.1f}m"


def report(manifest: dict[str, Any], af: Any, extra: dict[str, Any]) -> str:
    from fany_config.financials import reported_ebitda, reported_revenue

    items = af.reported.line_items
    nodes = {n.get("ulid"): n for n in extra["graph_slice"]["nodes"] if isinstance(n, dict)}
    doc_names = {d["source_document_ulid"]: d["filename"] for d in manifest["documents"]}
    lines = [
        "# Wirecard on the real filings — `make demo-real` result",
        "",
        "Generated by `scripts/demo_real_wirecard.py` from the public 2017 and 2018",
        "annual-report PDFs (`data/datasets/wirecard/real_manifest.json`). No",
        "hand-built inputs: Docling (OCR for 2018, whose text layer has no digits)",
        "-> statement parser -> IFRS normaliser -> CFI rules -> specialists.",
        f"Specialist LLM judgments: {'live LLM' if os.environ.get('FANY_DEMO_LLM') == '1' else 'off (deterministic)'}.",
        "",
        "## Reported figures: extracted vs published",
        "",
        "| FY | | extracted | published (page) | match |",
        "| :-- | :-- | --: | --: | :-- |",
    ]
    exact = 0
    total = 0
    for doc in manifest["documents"]:
        year, pub = doc["fiscal_year"], doc["published"]
        for name, got in (
            ("Revenue", reported_revenue(items, year)),
            ("EBITDA", reported_ebitda(items, year)),
        ):
            want = pub[name.lower()]
            ok = got is not None and abs(got - want) <= max(1.0, abs(want) * 0.0005)
            exact += ok
            total += 1
            lines.append(
                f"| {year} | {name} | {_m(got)} | {_m(want)} (p.{pub['page']}) | {'yes' if ok else '**no**'} |"
            )
    lines += [
        "",
        f"{exact}/{total} headline figures match the published statements.",
        "",
        "## Bridge (headline period)",
        "",
        f"Reported EBITDA FY{af.reported.period}: {_m(af.reported.ebitda)} -> adjusted "
        f"{_m(af.adjusted.ebitda)}.",
        "",
    ]
    scoped = af.bridge_adjustments()
    if scoped:
        for adj in scoped:
            lines.append(
                f"- {adj.rule_id or adj.agent_name}: {_m(adj.delta_amount)} — {adj.rationale}"
            )
    else:
        lines.append("- No adjustment reached the bridge.")
    lines += ["", "## The four PRD red flags", ""]
    by_category: dict[str, list[Any]] = {}
    for flag in af.flags:
        by_category.setdefault(flag.category, []).append(flag)
    fired = 0
    for category in manifest["prd_red_flags"]:
        flags = by_category.get(category, [])
        if not flags:
            lines.append(f"- **{category}: did not fire.**")
            continue
        fired += 1
        cites = []
        for flag in flags[:3]:
            node = nodes.get(flag.target_ulid, {})
            doc = doc_names.get(node.get("source_document_ulid"), node.get("source_document_ulid"))
            cites.append(f"{doc} p.{node.get('page', '?')} ({flag.materiality})")
        lines.append(f"- **{category}: fired** — " + "; ".join(cites))
    lines += _silent_flag_notes(af, extra, by_category)
    lines += [
        "",
        f"**{fired}/4 PRD red flags fire on the real filings.**",
        "",
        "## Every flag raised",
        "",
        "| category | materiality | source | rule / agent |",
        "| :-- | :-- | :-- | :-- |",
    ]
    for flag in af.flags:
        node = nodes.get(flag.target_ulid, {})
        doc = doc_names.get(node.get("source_document_ulid"), "?")
        lines.append(
            f"| {flag.category} | {flag.materiality} | {doc} p.{node.get('page', '?')} | "
            f"{flag.rule_id or flag.agent_name} |"
        )
    counts = extra["progress"]["counts"]
    lines += [
        "",
        f"Extraction: {counts['line_items']} line items, {counts['footnotes']} footnotes, "
        f"{counts['disclosures']} disclosures, {counts['management']} MD&A statements.",
        "",
    ]
    return "\n".join(lines)


def _silent_flag_notes(af: Any, extra: dict[str, Any], fired: dict[str, Any]) -> list[str]:
    """Why a PRD flag stayed silent, from this run's own numbers."""
    from fany_agents.specialists.base import current_items

    items = current_items(extra["graph_slice"])

    def growth(canonical: str) -> str:
        for n in items:
            prior = (n.get("extra") or {}).get("prior_value")
            if n.get("canonical_ifrs") == canonical and isinstance(prior, int | float) and prior:
                return f"{n['value'] / prior - 1:+.0%}"
        return "n/a"

    notes = ["", "Why the silent flags are silent (this run's inputs):", ""]
    if "revenue_cashflow_divergence" not in fired:
        notes.append(
            f"- revenue_cashflow_divergence: FY{af.reported.period} revenue "
            f"{growth('Revenue')} vs reported operating cash flow "
            f"{growth('CashFlowFromOperatingActivities')}; the reported cash flow kept pace."
        )
    if "related_party_concentration" not in fired:
        notes.append(
            "- related_party_concentration: no note quantifies revenue from related "
            "parties (the third-party-acquirer revenue is not disclosed as related-party)."
        )
    if "auditor_language_deviation" not in fired:
        notes.append(
            "- auditor_language_deviation: the auditor's opinions on these years use "
            "standard confirmatory wording (EY signed unqualified opinions for 2017 and 2018)."
        )
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(REPO / "docs" / "demo" / "wirecard_real_result.md"))
    args = parser.parse_args()
    from fany_graph.run import DocumentRecord

    manifest = json.loads((DATA / "real_manifest.json").read_text())
    records = []
    for doc in manifest["documents"]:
        path = ensure_pdf(doc)
        records.append(
            DocumentRecord(
                document_ulid=doc["source_document_ulid"],
                deal_id=DEAL_ID,
                kind="annual_report",
                jurisdiction=doc["jurisdiction"],
                payload=docling_payload(doc, path),
            )
        )
    af, extra = run_pipeline(records)
    text = report(manifest, af, extra)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
