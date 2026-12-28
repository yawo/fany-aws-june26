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


def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(__import__("os").environ):
        if name.startswith(("LLM_", "FANY_LLM_")):
            monkeypatch.delenv(name, raising=False)


def test_primary_slot_maps_all_categories(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("FANY_LLM_PRIMARY_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("FANY_LLM_PRIMARY_MODEL", "vendor/model-x")
    monkeypatch.setenv("FANY_LLM_PRIMARY_API_KEY", "slot-key")
    settings = _NoEnvFileSettings()  # type: ignore[call-arg]
    for category in ("fast_extract", "judgment", "critical_flag"):
        cfg = settings.llm_category(category)
        assert cfg.base_url == "https://openrouter.ai/api/v1"
        assert cfg.model == "vendor/model-x"
        assert cfg.api_key == "slot-key"


def test_secondary_slot_maps_critical_flag_and_wins_over_legacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # conftest legacy env stays set; slots must take precedence.
    monkeypatch.setenv("FANY_LLM_PRIMARY_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("FANY_LLM_PRIMARY_MODEL", "deepseek-chat")
    monkeypatch.setenv("FANY_LLM_PRIMARY_API_KEY", "primary-key")
    monkeypatch.setenv("FANY_LLM_SECONDARY_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
    monkeypatch.setenv("FANY_LLM_SECONDARY_MODEL", "glm-4-plus")
    monkeypatch.setenv("FANY_LLM_SECONDARY_API_KEY", "secondary-key")
    settings = _NoEnvFileSettings()  # type: ignore[call-arg]
    assert settings.llm_category("judgment").model == "deepseek-chat"
    critical = settings.llm_category("critical_flag")
    assert critical.model == "glm-4-plus"
    assert critical.api_key == "secondary-key"


def test_partial_slot_fails_closed_naming_missing_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("FANY_LLM_PRIMARY_BASE_URL", "https://api.deepseek.com/v1")
    with pytest.raises(ValidationError) as excinfo:
        _NoEnvFileSettings()  # type: ignore[call-arg]
    message = str(excinfo.value)
    assert "FANY_LLM_PRIMARY_MODEL" in message
    assert "FANY_LLM_PRIMARY_API_KEY" in message


def test_legacy_category_vars_still_work(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_llm_env(monkeypatch)
    for category in ("FAST_EXTRACT", "JUDGMENT", "CRITICAL_FLAG"):
        monkeypatch.setenv(f"LLM_{category}_OPENAI_BASE_URL", "https://example.test/v1")
        monkeypatch.setenv(f"LLM_{category}_OPENAI_MODEL", f"{category.lower()}-model")
        monkeypatch.setenv(f"LLM_{category}_OPENAI_API_KEY", "legacy-key")
    settings = _NoEnvFileSettings()  # type: ignore[call-arg]
    assert settings.llm_category("critical_flag").model == "critical_flag-model"
