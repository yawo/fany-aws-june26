"""Azure probe runner: per-capability OK/FAIL, never crashes, no keys."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "azure_probe", Path(__file__).resolve().parents[1] / "demo" / "azure_probe.py"
)
assert _spec and _spec.loader
azure_probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(azure_probe)


def test_run_probes_reports_ok_and_fail(capsys) -> None:
    def boom() -> str:
        raise RuntimeError("HTTP 401 invalid subscription key")

    code = azure_probe.run_probes(
        (("chat_primary", lambda: "reply='pong'"), ("embedding", boom))
    )
    out = capsys.readouterr().out
    assert code == 1
    assert "OK   chat_primary" in out
    assert "FAIL embedding: RuntimeError: HTTP 401" in out
    assert "1/2 OK" in out


def test_run_probes_all_ok_exit_zero(capsys) -> None:
    code = azure_probe.run_probes((("decision", lambda: "answers={}"),))
    assert code == 0
    assert "1/1 OK" in capsys.readouterr().out
