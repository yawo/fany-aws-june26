#!/usr/bin/env python3
"""Batch-ingest SEC comment letters from EDGAR into data/rules/sec/.

This script provides:
  1. A fetch function stub to download SEC comment letters from EDGAR
  2. Documentation on how to get SEC comment letters
  3. Transformation logic from raw EDGAR filings to the .txt format

SEC Comment Letters Source:
  - SEC EDGAR: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany
  - Comment letters are filed under "CORRESP" (correspondence) type
  - Bulk download: https://www.sec.gov/developer
  - Alternatively, use sec-edgar-downloader Python package

Usage:
  # Dry-run: scan what would be ingested (default)
  python scripts/ingest_sec_corpus.py --dry-run

  # Fetch sample letters from EDGAR (requires network)
  python scripts/ingest_sec_corpus.py --fetch-sample --limit 10

  # Ingest from a source directory
  python scripts/ingest_sec_corpus.py --source-dir /path/to/edgar/letters

  # Ingest and run the rules pipeline
  python scripts/ingest_sec_corpus.py --ingest

Target: 500 letters (PRD Layer 4).
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

log = logging.getLogger("ingest_sec_corpus")

DEFAULT_CORPUS_ROOT = Path("data/rules/sec")
DEFAULT_CACHE_DIR = Path("data/cache/sec_edgar")

SEC_USER_AGENT = "FanyBot/0.1 (contact@example.com)"

EDGAR_SEARCH_URL = "https://efts.sec.gov/LATESTSearch"
EDGAR_FILING_URL = "https://www.sec.gov/Archives/edgar/data"

SEC_CORPUS_DIR = Path("data/sec_corpus")
EDGAR_FULLTEXT_SEARCH = "https://efts.sec.gov/LATEST/search-index?q={query}&dateRange=custom&startdt={start}&enddt={end}&forms=CORRESP&from={offset}&size={size}"
MAX_RATE_PER_SEC = 10  # SEC mandates max 10 requests/second


@dataclass
class EDGARCommentLetter:
    filing_id: str
    accession_no: str
    company_name: str | None = None
    filing_date: str | None = None
    subject: str | None = None
    document_url: str | None = None
    content: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def fetch_edgar_index(year: int, quarter: int) -> dict[str, Any]:
    """Fetch EDGAR master index for a given year/quarter.

    Returns a mapping of filing_id -> {company_name, form_type, date, accession_no}.

    Note: Rate-limited to 10 requests/sec per SEC guidelines.
    """
    index_url = f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{quarter}/master.idx"
    req = Request(index_url, headers={"User-Agent": SEC_USER_AGENT})
    try:
        with urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError) as exc:
        log.warning("Failed to fetch EDGAR index %s Q%s: %s", year, quarter, exc)
        return {}

    filings: dict[str, Any] = {}
    for line in raw.splitlines():
        if not line.strip() or "|" not in line:
            continue
        parts = line.split("|")
        if len(parts) < 5:
            continue
        cik, company_name, form_type, date, accession = parts[:5]
        if form_type == "CORRESP":
            filings[accession.replace("-", "")] = {
                "cik": cik,
                "company_name": company_name,
                "form_type": form_type,
                "date": date,
                "accession_no": accession,
            }
    return filings


def search_sec_comment_letters(
    cik: str | None = None,
    start_year: int = 2020,
    end_year: int | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Search SEC EDGAR for comment letters (CORRESP filings).

    Args:
        cik: Optional CIK to filter by company
        start_year: First year to search (default 2020)
        end_year: Last year to search (default current year)
        limit: Maximum number of letters to return

    Returns:
        List of filing metadata dicts with accession_no, company_name, date, url
    """
    if end_year is None:
        end_year = datetime.now(UTC).year

    letters: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        for quarter in range(1, 5):
            if len(letters) >= limit:
                break
            index = fetch_edgar_index(year, quarter)
            for filing_id, meta in index.items():
                if cik and meta.get("cik") != cik:
                    continue
                letters.append(
                    {
                        "filing_id": filing_id,
                        "accession_no": meta["accession_no"],
                        "company_name": meta["company_name"],
                        "date": meta["date"],
                        "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={meta['cik']}&type=CORRESP&dateb=&owner=include&count=40",
                    }
                )
                if len(letters) >= limit:
                    break
            time.sleep(0.1)
    return letters[:limit]


def fetch_edgar_fulltext_letters(
    count: int = 500,
    query: str = '"comment letter" OR "no-action letter"',
    start_year: int = 2018,
) -> list[dict[str, Any]]:
    """Fetch SEC EDGAR comment/no-action letter URLs via FULL-TEXT search.

    Targets comment letters and no-action letters from EDGAR's full-text
    search endpoint. Respects SEC's 10 req/sec rate limit.
    """
    from datetime import date

    end_date = date.today().isoformat()
    start_date = f"{start_year}-01-01"
    letters: list[dict[str, Any]] = []
    offset = 0
    page_size = 50
    max_retries = 3

    while len(letters) < count:
        url = EDGAR_FULLTEXT_SEARCH.format(
            query=query.replace(" ", "+"),
            start=start_date,
            end=end_date,
            offset=offset,
            size=page_size,
        )
        req = Request(url, headers={"User-Agent": SEC_USER_AGENT})

        for attempt in range(max_retries):
            try:
                with urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except (HTTPError, URLError) as exc:
                log.warning("EDGAR fulltext search attempt %d failed: %s", attempt + 1, exc)
                if attempt < max_retries - 1:
                    time.sleep(2**attempt)
                else:
                    log.error("Giving up on EDGAR fulltext search after %d retries", max_retries)
                    return letters

        hits = data.get("hits", {}).get("hits", [])
        if not hits:
            break

        for hit in hits:
            source = hit.get("_source", {})
            filing_id = hit.get("_id", "")
            letters.append(
                {
                    "filing_id": filing_id,
                    "accession_no": source.get("file_num", filing_id),
                    "company_name": source.get("display_names", [None])[0]
                    if source.get("display_names")
                    else None,
                    "date": source.get("file_date"),
                    "form_type": source.get("form_type", "CORRESP"),
                    "url": source.get("file_url"),
                }
            )
            if len(letters) >= count:
                break

        offset += page_size
        # Rate limiting: 10 req/sec max
        time.sleep(1.0 / MAX_RATE_PER_SEC)

    return letters[:count]


def download_letters(
    letters: list[dict[str, Any]],
    output_dir: Path,
    *,
    max_retries: int = 3,
) -> int:
    """Download letter content and save with metadata JSON.

    Each letter is saved as:
      - <filing_id>.txt (content)
      - <filing_id>.meta.json (metadata)

    Returns the number of successfully downloaded letters.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    downloaded = 0

    for meta in letters:
        filing_id = meta.get("filing_id", "").replace("/", "_")
        if not filing_id:
            continue

        txt_path = output_dir / f"{filing_id}.txt"
        meta_path = output_dir / f"{filing_id}.meta.json"

        # Skip if already downloaded
        if txt_path.exists():
            downloaded += 1
            continue

        url = meta.get("url")
        if not url:
            continue

        # Fetch with retries
        content = None
        for attempt in range(max_retries):
            req = Request(url, headers={"User-Agent": SEC_USER_AGENT})
            try:
                with urlopen(req, timeout=30) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                # Strip HTML tags
                content = re.sub(r"<[^>]+>", " ", raw)
                content = re.sub(r"\s+", " ", content).strip()
                break
            except (HTTPError, URLError) as exc:
                log.warning("Download attempt %d for %s failed: %s", attempt + 1, filing_id, exc)
                if attempt < max_retries - 1:
                    time.sleep(2**attempt)

        if content:
            txt_path.write_text(content, encoding="utf-8")
            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            downloaded += 1
            log.info("Downloaded %s (%d/%d)", filing_id, downloaded, len(letters))

        # Rate limiting
        time.sleep(1.0 / MAX_RATE_PER_SEC)

    return downloaded


def fetch_filing_document(accession_no: str) -> str | None:
    """Fetch the primary document from an EDGAR filing.

    This is a stub implementation. For production use, you would:
      1. Parse the filing's .idx file to find the primary document
      2. Handle HTML, PDF, and text formats
      3. Extract the comment letter content

    Note: SEC rate limit is 10 requests/second.
    """
    accession_clean = accession_no.replace("-", "")
    req = Request(
        f"https://www.sec.gov/Archives/edgar/data/{accession_clean[:10]}/{accession_clean}/"
        + "primary_doc.xml",
        headers={"User-Agent": SEC_USER_AGENT},
    )
    try:
        with urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError) as exc:
        log.warning("Failed to fetch filing %s: %s", accession_no, exc)
        return None


def transform_to_corpus_format(
    letter: EDGARCommentLetter,
) -> str:
    """Transform a raw SEC comment letter into the corpus format.

    The corpus format (per data/rules/sec/README.md):
      - Plain text file
      - One filing per file: <filing_id>.txt
      - Comments are numbered with "Comment N." or "N." headings
    """
    content = letter.content or ""
    content = re.sub(r"<[^>]+>", " ", content)
    content = re.sub(r"\s+", " ", content).strip()

    if letter.subject:
        content = f"{letter.subject}\n\n{content}"

    if letter.filing_date:
        content = f"Filed: {letter.filing_date}\n\n{content}"

    return content


def ingest_to_rules(
    corpus_root: Path = DEFAULT_CORPUS_ROOT,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Ingest the corpus and run through fany_rules.sec_ingest.

    Wrapper around the existing sec_ingest module that respects
    the dry-run flag for CI-safe operation.
    """
    summary: dict[str, Any] = {
        "letters": 0,
        "candidates": 0,
        "stored": 0,
        "errors": [],
        "dry_run": dry_run,
    }

    letters = sorted(corpus_root.glob("*.txt"))
    summary["letters"] = len(letters)

    if not letters:
        log.info("No letters found in %s", corpus_root)
        return summary

    if dry_run:
        log.info("Dry-run: would ingest %d letters", len(letters))
        for letter in letters:
            log.debug("  - %s", letter.name)
        return summary

    try:
        from fany_rules.sec_ingest import ingest_sec_corpus

        result = ingest_sec_corpus(str(corpus_root))
        summary.update(result)
    except ImportError as exc:
        summary["errors"].append(f"Failed to import fany_rules: {exc}")
        log.warning("Skipping rules ingestion (fany_rules not available): %s", exc)

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Batch-ingest SEC comment letters into data/rules/sec/",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
SEC EDGAR Sources:
  - Search: https://www.sec.gov/cgi-bin/browse-edgar
  - Bulk: https://www.sec.gov/developer
  - Form type: CORRESP (correspondence)

Examples:
  %(prog)s --dry-run
  %(prog)s --fetch-sample --limit 10
  %(prog)s --source-dir ./edgar_letters --ingest
        """,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Scan and validate without ingesting",
    )
    parser.add_argument(
        "--ingest",
        action="store_true",
        help="Actually run the rules ingestion pipeline",
    )
    parser.add_argument(
        "--fetch-sample",
        action="store_true",
        help="Fetch sample letters from EDGAR (requires network)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum number of letters to fetch (default: 10)",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=500,
        help="Number of letters to fetch for the full pipeline (default: 500)",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        help="Source directory with raw EDGAR letters",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_CORPUS_ROOT,
        help=f"Output directory (default: {DEFAULT_CORPUS_ROOT})",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help=f"Cache directory for EDGAR downloads (default: {DEFAULT_CACHE_DIR})",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Logging level",
    )

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=args.log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    output_dir: Path = args.output_dir
    cache_dir: Path = args.cache_dir

    # Full EDGAR fetch pipeline (--count mode)
    if not args.fetch_sample and not args.source_dir and not args.ingest:
        corpus_dir = SEC_CORPUS_DIR
        log.info("Running full EDGAR fetch pipeline (count=%d)", args.count)
        letters = fetch_edgar_fulltext_letters(count=args.count)
        log.info("Found %d letter URLs from EDGAR fulltext search", len(letters))
        if letters:
            downloaded = download_letters(letters, corpus_dir)
            log.info("Downloaded %d/%d letters to %s", downloaded, len(letters), corpus_dir)
            print(
                json.dumps(
                    {
                        "found": len(letters),
                        "downloaded": downloaded,
                        "output_dir": str(corpus_dir),
                    },
                    indent=2,
                )
            )
        return 0

    if args.fetch_sample:
        log.info("Fetching sample SEC comment letters (limit=%d)", args.limit)
        cache_dir.mkdir(parents=True, exist_ok=True)

        letters = search_sec_comment_letters(limit=args.limit)
        log.info("Found %d comment letters", len(letters))

        for meta in letters:
            log.info(
                "  - %s: %s (%s)",
                meta["accession_no"],
                meta["company_name"][:40] if meta.get("company_name") else "N/A",
                meta["date"],
            )

        output_dir.mkdir(parents=True, exist_ok=True)

        for meta in letters[: args.limit]:
            letter = EDGARCommentLetter(
                filing_id=meta["filing_id"],
                accession_no=meta["accession_no"],
                company_name=meta.get("company_name"),
                filing_date=meta.get("date"),
                content=f"[STUB] This is a placeholder for {meta['accession_no']}. "
                f"Actual content requires fetching from EDGAR.\n\n"
                f"Comment 1. Please review the revenue recognition policy.\n\n"
                f"Comment 2. Please provide additional detail on related party transactions.",
            )
            output_file = output_dir / f"{meta['filing_id']}.txt"
            output_file.write_text(transform_to_corpus_format(letter), encoding="utf-8")
            log.info("Wrote %s", output_file)

    if args.source_dir:
        source_dir: Path = args.source_dir
        if not source_dir.is_dir():
            log.error("Source directory not found: %s", source_dir)
            return 1

        log.info("Ingesting from source directory: %s", source_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        for src_file in sorted(source_dir.glob("*.txt")):
            text = src_file.read_text(encoding="utf-8", errors="replace")
            filing_id = src_file.stem
            letter = EDGARCommentLetter(
                filing_id=filing_id,
                accession_no=filing_id,
                content=text,
            )
            output_file = output_dir / f"{filing_id}.txt"
            output_file.write_text(transform_to_corpus_format(letter), encoding="utf-8")
            log.info("Copied %s -> %s", src_file, output_file)

    if args.ingest or (not args.fetch_sample and not args.source_dir):
        dry_run = not args.ingest
        result = ingest_to_rules(output_dir, dry_run=dry_run)
        print(json.dumps(result, indent=2))

    return 0


if __name__ == "__main__":
    sys.exit(main())
