"""Compliance-pack link checker (AGENTS_11 — M9 success criterion).

"docs/compliance/eu_ai_act.md maps each EU AI Act high-risk requirement to a
concrete artifact." This test is a link checker: every artifact path the
compliance doc cites must exist in the worktree, and every test name it cites
must resolve to a real test. A doc that points at a missing file is not
compliance evidence — it is a broken promise.

Coverage:
- The compliance doc exists and has the obligation → artifact map.
- Every code/doc path cited under "Artifact (open it)" + the obligation rows
  resolves to a real file in the worktree.
- Every test cited as evidence resolves to a real test function so the
  compliance pack cannot claim coverage that does not exist.
- The four PRD EU AI Act evidence items (audit trail, confidence, versioned
  rules, Presidio, explainability, human-in-the-loop) each have a section.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPLIANCE_DOC = REPO_ROOT / "docs" / "compliance" / "eu_ai_act.md"


def _doc() -> str:
    assert COMPLIANCE_DOC.exists(), f"compliance doc missing: {COMPLIANCE_DOC}"
    return COMPLIANCE_DOC.read_text(encoding="utf-8")


#: Section headers the AGENTS_11 compliance pack must contain (one per PRD
#: evidence item: audit trail, confidence, versioned rules, Presidio,
#: explainability, human-in-the-loop, accuracy/robustness).
REQUIRED_SECTIONS = (
    "Audit trail exists + is versioned",
    "Confidence levels on every adjustment",
    "Versioned rules engine",
    "Presidio anonymisation in place",
    "Explainability: every output number traceable to source",
    "Human-in-the-loop feedback pathway",
)


def test_compliance_doc_exists_and_has_required_sections() -> None:
    text = _doc()
    for section in REQUIRED_SECTIONS:
        assert section in text, f"compliance doc missing required section: {section!r}"


#: Match backtick-quoted paths inside the artifact table + body. We keep the
#: matcher conservative: a path must look like a repo-relative location with
#: an extension (``foo/bar.py``, ``foo/bar.md``, ``foo/bar.yml``) or a
#: ``data/`` / ``infra/`` tree. Bare prose like ``Art. 12`` is excluded.
_PATH_RE = re.compile(r"`([a-zA-Z0-9_./-]+/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\.[a-z]+)`")


def _cited_paths() -> set[str]:
    return set(_PATH_RE.findall(_doc()))


def test_every_cited_artifact_path_exists() -> None:
    """Every ``foo/bar.py`` / ``foo/bar.md`` path cited must exist."""
    missing = []
    for path in sorted(_cited_paths()):
        # Skip obviously-external tokens (none expected, but be defensive).
        if path.startswith(("http://", "https://")):
            continue
        if not (REPO_ROOT / path).exists():
            missing.append(path)
    assert not missing, (
        "compliance doc cites artifact paths that do not exist in the worktree: "
        + ", ".join(missing)
    )


#: Match the test-function citations the doc makes as evidence. The compliance
#: pack cites tests as ``tests/e2e/test_xxx.py::test_yyy`` or
#: ``tests/.../test_xxx.py::test_yyy`` (one path::function per line).
_TEST_RE = re.compile(r"`(tests/[a-zA-Z0-9_/.-]+\.py)::([a-zA-Z0-9_]+)`")


def test_every_cited_test_function_exists() -> None:
    """Every ``tests/.../test_x.py::test_y`` citation must resolve to a test.

    A compliance pack that claims coverage by a test which does not exist is
    worse than no claim: it is a false assurance. This parses the doc's
    function-id citations and confirms each is a real test file + that the
    file actually defines the named function (parsed defensively).
    """
    cited = _TEST_RE.findall(_doc())
    assert cited, "compliance doc cites no tests as evidence"
    missing: list[str] = []
    for rel_path, func in cited:
        path = REPO_ROOT / rel_path
        if not path.exists():
            missing.append(f"{rel_path} (file missing)")
            continue
        # Parse the file's top-level defs without importing it (keep the test
        # collection cheap + side-effect-free). A `def func(` line counts.
        source = path.read_text(encoding="utf-8")
        pattern = re.compile(rf"^\s*def\s+{re.escape(func)}\s*\(", re.MULTILINE)
        if not pattern.search(source):
            missing.append(f"{rel_path}::{func}")
    assert not missing, "compliance doc cites tests that do not exist: " + ", ".join(missing)


def test_compliance_doc_cites_the_obligation_table() -> None:
    """The obligation → artifact map (Art. 9–15) must be present."""
    text = _doc()
    for article in ("Art. 9", "Art. 12", "Art. 13", "Art. 14", "Art. 15"):
        assert article in text, f"compliance doc does not address {article}"


def test_compliance_doc_records_known_gaps() -> None:
    """Honesty about gaps is part of the evidence (AGENTS_11 implementation note)."""
    text = _doc()
    assert "Known gaps" in text, "compliance doc must record known gaps/follow-ups"
    # The AGENTS_03 disclosure-enrichment gap is the one AGENTS_11 works around
    # in tests/e2e/_enrichment.py; the doc must acknowledge it rather than hide it.
    assert "enrichment" in text.lower() or "AGENTS_03" in text


def test_make_e2e_is_documented_as_the_one_command_proof() -> None:
    """The doc must point at the one-command proof (AGENTS_11 DoD)."""
    text = _doc()
    assert "make e2e" in text
    assert "docker compose up" in text
