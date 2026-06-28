from __future__ import annotations

import pytest
from fany_config.secrets import EnvSecretProvider, SecretProvider, get_secret_provider


def test_env_provider_returns_set_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MY_SECRET", "shhh")
    provider = EnvSecretProvider()
    assert provider.get("MY_SECRET") == "shhh"


def test_env_provider_raises_on_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEFINITELY_NOT_SET", raising=False)
    provider = EnvSecretProvider()
    with pytest.raises(KeyError):
        provider.get("DEFINITELY_NOT_SET")


def test_get_secret_provider_returns_protocol() -> None:
    provider = get_secret_provider()
    # EnvSecretProvider satisfies the SecretProvider protocol structurally.
    assert isinstance(provider, EnvSecretProvider)
    assert hasattr(provider, "get")


class _RecordingProvider:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get(self, name: str) -> str:
        self.calls.append(name)
        return f"recorded-{name}"


def test_custom_provider_satisfies_protocol() -> None:
    provider: SecretProvider = _RecordingProvider()
    assert provider.get("foo") == "recorded-foo"
