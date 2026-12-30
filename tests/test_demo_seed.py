"""Demo seed extraction polling (async extraction race)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "demo_seed", Path(__file__).resolve().parents[1] / "demo" / "demo_seed.py"
)
assert _spec and _spec.loader
demo_seed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_seed)


def test_wait_for_extraction_polls_until_terminal() -> None:
    states = [
        (200, {"documents": [{"filename": "a.pdf", "status": "uploaded"}]}),
        (200, {"documents": [{"filename": "a.pdf", "status": "extracted"}]}),
    ]
    result = demo_seed.wait_for_extraction("tok", fetch=lambda: states.pop(0), sleep=lambda _: None)
    assert result == {"a.pdf": "extracted"}

# ci: retrigger (EvidencePanel timing flake)


def test_xlsx_is_byte_identical_across_runs() -> None:
    # Ingestion dedupes by sha256 per deal; zip timestamps must not vary,
    # or every seed rerun stacks another copy of the workbook.
    import hashlib
    import io
    import zipfile

    first, second = demo_seed.make_xlsx(), demo_seed.make_xlsx()
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()
    dates = {i.date_time for i in zipfile.ZipFile(io.BytesIO(first)).infolist()}
    assert dates == {(2024, 1, 1, 0, 0, 0)}


def test_audit_and_interim_docs_classify_for_readiness() -> None:
    from fany_ingestion.classifier import classify

    assert classify(demo_seed.AUDIT_OPINION).kind == "audit_opinion"
    assert classify(demo_seed.INTERIM).kind == "interim"
    assert "FICTIF" in demo_seed.AUDIT_OPINION
    assert "FICTIF" in demo_seed.INTERIM


def test_demo_workbook_tieouts_pass() -> None:
    # The stated TB total must include the balancing debit line, or the
    # stated_total tie-out fails by exactly that line (1,500k live).
    from fany_diligence import parse_workbook, reconcile_workbooks

    parsed = parse_workbook(
        demo_seed.make_xlsx(), "nordwind_balance_et_pl_2024.xlsx", document_id="demo"
    )
    assert not parsed.exceptions
    assessment = reconcile_workbooks([parsed])
    failed = [c for c in assessment.checks if c.status.value == "fail"]
    assert failed == [], [(c.check_id, c.difference) for c in failed]
