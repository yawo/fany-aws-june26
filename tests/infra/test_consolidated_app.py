"""One app, six containers (REVIEW_OPUS_OCT H2).

``docker compose up`` (no profiles) must start at most six containers, the
app runner must serve every service the compose file used to run, and no
deferred service may be on the deploy path.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]


def _app_main():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("app_main", REPO / "infra" / "app_main.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["app_main"] = module
    spec.loader.exec_module(module)
    return module


def test_compose_starts_at_most_six_containers() -> None:
    compose = yaml.safe_load((REPO / "infra" / "docker-compose.yml").read_text())
    default = [name for name, svc in compose["services"].items() if not svc.get("profiles")]
    assert len(default) <= 6, default
    assert {"app", "postgres", "falkordb", "minio", "redis"} <= set(default)
    assert not {"teams", "integrations", "branding"} & set(compose["services"])


def test_app_runner_serves_every_core_service_on_a_unique_port() -> None:
    app_main = _app_main()
    entries = [*app_main.SERVICES, app_main.PORTAL]
    ports = [port for _, _, port in entries]
    assert len(ports) == len(set(ports))
    for _prefix, target, _port in entries:
        module, _, attr = target.lstrip("*").partition(":")
        assert importlib.util.find_spec(module) is not None, module
        assert attr
    assert not set(app_main.DEFERRED) & {prefix for prefix, _, _ in entries}


def test_base_urls_point_at_the_in_process_servers(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    app_main = _app_main()
    for prefix, _, _ in [*app_main.SERVICES, app_main.PORTAL]:
        monkeypatch.delenv(f"{prefix}_BASE_URL", raising=False)
    monkeypatch.setenv("RULES_BASE_URL", "http://explicit:1")  # an explicit URL wins
    app_main.configure_env()
    import os

    assert os.environ["AGENTS_BASE_URL"] == "http://127.0.0.1:8085"
    assert os.environ["RULES_BASE_URL"] == "http://explicit:1"


def test_legacy_docker_hostname_base_urls_rewritten_to_loopback(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Old .env files carry http://auth:8093 etc.; those containers are gone."""
    app_main = _app_main()
    for prefix, _, _ in [*app_main.SERVICES, app_main.PORTAL]:
        monkeypatch.delenv(f"{prefix}_BASE_URL", raising=False)
    monkeypatch.setenv("AUTH_BASE_URL", "http://auth:8093")
    monkeypatch.setenv("AGENTS_BASE_URL", "http://agents:8085")
    monkeypatch.setenv("RULES_BASE_URL", "https://rules.example.com")
    app_main.configure_env()
    import os

    assert os.environ["AUTH_BASE_URL"] == "http://127.0.0.1:8093"
    assert os.environ["AGENTS_BASE_URL"] == "http://127.0.0.1:8085"
    assert os.environ["RULES_BASE_URL"] == "https://rules.example.com"
