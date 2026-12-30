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


def test_preload_imports_factories_sequentially_and_fails_fast(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Concurrent service imports raced on fany_config (partial __init__ /
    module-lock deadlock) and the ingestion thread died silently. Preload
    must import in the main thread, in order, and propagate failures."""
    import types

    app_main = _app_main()
    order: list[str] = []
    plain = types.ModuleType("fake_plain_service")
    plain.app = object()  # type: ignore[attr-defined]
    factory = types.ModuleType("fake_factory_service")

    def create_app() -> object:
        order.append("factory")
        return object()

    factory.create_app = create_app  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fake_plain_service", plain)
    monkeypatch.setitem(sys.modules, "fake_factory_service", factory)
    entries = (
        ("PLAIN", "fake_plain_service:app", 19001),
        ("FACTORY", "*fake_factory_service:create_app", 19002),
    )
    apps = app_main.preload_services(entries)
    assert apps["PLAIN"] is plain.app  # type: ignore[attr-defined]
    assert order == ["factory"]
    assert apps["FACTORY"] is not None

    broken = types.ModuleType("fake_broken_service")
    monkeypatch.setitem(sys.modules, "fake_broken_service", broken)
    import pytest

    with pytest.raises(AttributeError):
        app_main.preload_services((("BROKEN", "fake_broken_service:app", 19003),))


def test_dead_service_thread_exits_process() -> None:
    """A crashed/stopped service must not hide behind a healthy portal."""
    app_main = _app_main()
    exits: list[int] = []

    class Crashing:
        def run(self) -> None:
            raise RuntimeError("boom")

    class Stopping:
        def run(self) -> None:
            return None

    app_main._run_service("INGESTION", Crashing(), exit_process=exits.append)
    app_main._run_service("INGESTION", Stopping(), exit_process=exits.append)
    assert exits == [1, 1]


def test_every_service_factory_imports_sequentially(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Regression: importing every deployed service app (incl. the models
    factory) one after another, as boot now does, must succeed — this is
    the exact sequence that died on fany_config exports when threaded."""
    app_main = _app_main()
    for prefix, _, _ in [*app_main.SERVICES, app_main.PORTAL]:
        monkeypatch.delenv(f"{prefix}_BASE_URL", raising=False)
    app_main.configure_env()
    apps = app_main.preload_services((*app_main.SERVICES, app_main.PORTAL))
    assert set(apps) == {prefix for prefix, _, _ in [*app_main.SERVICES, app_main.PORTAL]}
    assert all(app is not None for app in apps.values())

# ci: retrigger (portal timing flake, no portal code changed)
