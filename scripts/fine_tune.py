#!/usr/bin/env python3
"""Unsloth fine-tuning pipeline (Year 2).

# ponytail: stub for Year 2
Reads audit trail exports (JSON lines from data/audit_exports/), converts
them into SFT training pairs (instruction/response format), and outputs to
data/sft_dataset/train.jsonl.

Usage:
  python scripts/fine_tune.py
  python scripts/fine_tune.py --input-dir data/audit_exports --output data/sft_dataset/train.jsonl
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

log = logging.getLogger("fine_tune")

DEFAULT_INPUT_DIR = Path("data/audit_exports")
DEFAULT_OUTPUT = Path("data/sft_dataset/train.jsonl")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert audit trail exports to SFT training pairs."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=DEFAULT_INPUT_DIR,
        help="Directory containing JSONL audit export files.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output path for the SFT dataset.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print conversion stats without writing output.",
    )
    return parser.parse_args(argv)


def load_audit_events(input_dir: Path) -> list[dict[str, object]]:
    """Load all JSONL audit events from the input directory."""
    events: list[dict[str, object]] = []
    if not input_dir.exists():
        log.warning("input directory does not exist: %s", input_dir)
        return events
    for path in sorted(input_dir.glob("*.jsonl")):
        with path.open() as f:
            for line in f:
                line = line.strip()
                if line:
                    events.append(json.loads(line))
    return events


def convert_to_sft_pair(event: dict[str, object]) -> dict[str, str] | None:
    """Convert an audit event to an instruction/response SFT pair.

    # ponytail: stub for Year 2
    The conversion heuristic will be refined based on the actual audit event
    schema. For now, uses the event action as instruction context and the
    event details as the response.
    """
    action = event.get("action", "")
    details = event.get("details", event.get("result", ""))
    if not action or not details:
        return None
    return {
        "instruction": f"Given this audit action: {action}",
        "response": json.dumps(details, default=str),
    }


def run(args: argparse.Namespace) -> int:
    """Main pipeline: load, convert, write."""
    events = load_audit_events(args.input_dir)
    log.info("loaded %d audit events from %s", len(events), args.input_dir)

    pairs = []
    for event in events:
        pair = convert_to_sft_pair(event)
        if pair:
            pairs.append(pair)

    log.info("converted %d/%d events to SFT pairs", len(pairs), len(events))

    if args.dry_run:
        print(f"[dry-run] Would write {len(pairs)} training pairs to {args.output}")
        return 0

    # Ensure output directory exists
    args.output.parent.mkdir(parents=True, exist_ok=True)

    with args.output.open("w") as f:
        for pair in pairs:
            f.write(json.dumps(pair) + "\n")

    log.info("wrote %d training pairs to %s", len(pairs), args.output)

    # ponytail: stub for Year 2 — Unsloth training integration
    print(
        "\n[INFO] SFT dataset prepared. Unsloth fine-tuning integration is not yet "
        "implemented. When ready, this script will call the Unsloth trainer with "
        f"the prepared dataset at: {args.output}"
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.exit(run(parse_args()))
