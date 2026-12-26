"""Shared pytest fixtures for the fany workspace.

Most tests must run without real LLM credentials or live infra, so we set a
complete set of dummy env vars before Settings is first instantiated.
"""

from __future__ import annotations

import os

import pytest

_DUMMY_ENV = {
    "LLM_FAST_EXTRACT_OPENAI_BASE_URL": "http://mock-fast:8000/v1",
    "LLM_FAST_EXTRACT_OPENAI_MODEL": "fast-mock",
    "LLM_FAST_EXTRACT_OPENAI_API_KEY": "sk-fast-mock",
    "LLM_JUDGMENT_OPENAI_BASE_URL": "http://mock-judgment:8000/v1",
    "LLM_JUDGMENT_OPENAI_MODEL": "judgment-mock",
    "LLM_JUDGMENT_OPENAI_API_KEY": "sk-judgment-mock",
    "LLM_CRITICAL_FLAG_OPENAI_BASE_URL": "http://mock-critical:8000/v1",
    "LLM_CRITICAL_FLAG_OPENAI_MODEL": "critical-mock",
    "LLM_CRITICAL_FLAG_OPENAI_API_KEY": "sk-critical-mock",
    "POSTGRES_DSN": "postgresql://fany:fany_dev_password@localhost:5432/fany",
    "FALKORDB_URL": "redis://localhost:7379/0",
    "MINIO_ENDPOINT": "localhost:9000",
    "MINIO_ROOT_USER": "fany",
    "MINIO_ROOT_PASSWORD": "fany_dev_password",
    "REDIS_URL": "redis://localhost:6379/0",
    "DOCUMENT_ENCRYPTION_KEY": "dev-do-not-use-in-prod-32bytes-base64==",
    "PRESIDIO_ENABLED": "false",
    "ARQ_SCHEDULER_ENABLED": "true",
    "LLM_COST_TRACKING_ENABLED": "true",
}

# Set dummy env at import time too: some subpackage conftests import service
# apps (which instantiate Settings) during collection, before the autouse
# fixture below runs. Without this, `pytest tests` fails collection with
# Settings validation errors in a clean environment (e.g. GitHub Actions).
for _key, _value in _DUMMY_ENV.items():
    os.environ.setdefault(_key, _value)


@pytest.fixture(autouse=True)
def _dummy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in _DUMMY_ENV.items():
        # An explicitly exported value wins (e.g. POSTGRES_DSN for a throwaway
        # database): forcing the dev DSN once pointed infra tests' TRUNCATEs
        # at the developer's live database.
        monkeypatch.setenv(key, os.environ.get(key, value) if key == "POSTGRES_DSN" else value)
    # Reset cached settings + llm clients so each test sees the env above.
    from fany_config import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    import fany_llm.router as router_mod

    router_mod.reset_client_cache()

    # FULL_REVIEW_1 D3: reset the LLM cost tracker singleton so cost-tracking
    # tests do not leak spend across each other or into the rest of the suite.
    try:
        from fany_llm.cost import set_tracker

        set_tracker(None)
    except Exception:
        pass


_FAILED_NODEIDS: list[str] = []


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when == "call" and report.failed:
        _FAILED_NODEIDS.append(report.nodeid)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    # Surface failed nodeids as GitHub Actions annotations so CI failures are
    # diagnosable from the check-run annotations API without log access.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for nodeid in _FAILED_NODEIDS:
            terminalreporter.write_line(f"::error title=Failed test::{nodeid}")
