"""DD Milestone 0: exactly one canonical source per skill name."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "data-room-ingestion",
    "financial-due-diligence",
    "commercial-due-diligence",
    "lbo-modeling",
    "spa-financial-mechanics",
}


def _skill_names() -> list[str]:
    names: list[str] = []
    for skill in sorted((ROOT / "research/skills").glob("*/SKILL.md")):
        match = re.search(r"^name:\s*(\S+)\s*$", skill.read_text(), flags=re.MULTILINE)
        assert match, f"{skill} has no name: frontmatter"
        names.append(match.group(1))
    return names


def test_exactly_one_canonical_source_per_skill() -> None:
    names = _skill_names()
    assert len(names) == len(set(names)), f"duplicate skill names: {names}"
    assert set(names) == EXPECTED
    assert names.count("financial-due-diligence") == 1


def test_inventory_readme_lists_all_five_skills() -> None:
    readme = (ROOT / "research/skills/README.md").read_text()
    for name in EXPECTED:
        assert name in readme
    assert "reference_only" in readme
