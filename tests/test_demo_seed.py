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
