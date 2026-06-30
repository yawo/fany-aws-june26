from __future__ import annotations

import pytest
from fany_config import LLM_CATEGORIES, get_settings
from fany_config.settings import Settings
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict


class _NoEnvFileSettings(Settings):
    """Same as Settings but never reads a .env file, so missing env raises."""

    model_config = SettingsConfigDict(
        env_file=None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


def test_valid_env_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    # conftest already sets a full dummy env; just confirm it loads.
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.llm_fast_extract_openai_model == "fast-mock"
    assert settings.document_encryption_key
    assert settings.presidio_enabled is False


def test_missing_required_env_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    # Wipe one required var and read no .env file so it cannot be backfilled.
    monkeypatch.delenv("LLM_JUDGMENT_OPENAI_API_KEY", raising=False)
    get_settings.cache_clear()
    with pytest.raises(ValidationError):
        _NoEnvFileSettings()  # type: ignore[call-arg]


def test_llm_category_unknown_raises() -> None:
    settings = get_settings()
    with pytest.raises(ValueError):
        settings.llm_category("bogus")


def test_llm_category_returns_config() -> None:
    settings = get_settings()
    cfg = settings.llm_category("critical_flag")
    assert cfg.base_url
    assert cfg.model == "critical-mock"
    assert cfg.api_key


def test_rate_card_defaults_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    settings = get_settings()
    in_rate, out_rate = settings.rate_card("judgment")
    assert in_rate > 0 and out_rate > 0
    monkeypatch.setenv("LLM_RATE_CARD_JUDGMENT_INPUT", "0.5")
    get_settings.cache_clear()
    settings = get_settings()
    in_rate, _ = settings.rate_card("judgment")
    assert in_rate == 0.5


def test_categories_include_optional_embeddings() -> None:
    assert LLM_CATEGORIES == ("fast_extract", "judgment", "critical_flag", "embeddings")
    # embeddings is optional (off by default); the others are required at boot.
