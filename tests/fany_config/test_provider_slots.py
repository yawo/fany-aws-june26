"""Capability slots (embedding/reranking/decision/doc-parse): hermetic."""

from __future__ import annotations

import os

import pytest
from fany_config.provider_slots import (
    PartialSlotError,
    auth_headers,
    capability_endpoint,
    normalize_openai_base_url,
    slot_from_env,
)
from fany_config.settings import Settings
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict

AZURE_ROOT = "https://hotepconseil.services.ai.azure.com"


class _NoEnvFileSettings(Settings):
    model_config = SettingsConfigDict(
        env_file=None, env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )


def _clear_slot_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(("FANY_EMBEDDING_", "FANY_RERANKING_", "FANY_DECISION_",
                            "FANY_DOC_PARSE_", "AZURE_OPENAI_")):
            monkeypatch.delenv(name, raising=False)


# ---- URL normalization / route construction -------------------------------


def test_azure_root_normalizes_to_openai_v1() -> None:
    assert normalize_openai_base_url(AZURE_ROOT) == f"{AZURE_ROOT}/openai/v1"
    assert normalize_openai_base_url(f"{AZURE_ROOT}/") == f"{AZURE_ROOT}/openai/v1"
    assert normalize_openai_base_url(f"{AZURE_ROOT}/openai/v1") == f"{AZURE_ROOT}/openai/v1"
    assert normalize_openai_base_url("https://api.deepseek.com/v1") == "https://api.deepseek.com/v1"


@pytest.mark.parametrize(
    ("kind", "base", "expected"),
    [
        ("embedding", AZURE_ROOT, f"{AZURE_ROOT}/openai/v1"),
        ("embedding", f"{AZURE_ROOT}/openai/v1", f"{AZURE_ROOT}/openai/v1"),
        ("reranking", AZURE_ROOT, f"{AZURE_ROOT}/providers/cohere/v2/rerank"),
        # Full capability endpoint as base: suffix stripped, route rebuilt.
        ("reranking", f"{AZURE_ROOT}/providers/cohere/v2/rerank",
         f"{AZURE_ROOT}/providers/cohere/v2/rerank"),
        ("reranking", f"{AZURE_ROOT}/openai/v1", f"{AZURE_ROOT}/providers/cohere/v2/rerank"),
        ("doc_parse", AZURE_ROOT, f"{AZURE_ROOT}/providers/cohere/v2/parse"),
        ("doc_parse", f"{AZURE_ROOT}/providers/cohere/v2/parse",
         f"{AZURE_ROOT}/providers/cohere/v2/parse"),
        ("decision", AZURE_ROOT, f"{AZURE_ROOT}/providers/microsoft/v1/systemone"),
        ("decision", f"{AZURE_ROOT}/providers/microsoft/v1/systemone",
         f"{AZURE_ROOT}/providers/microsoft/v1/systemone"),
        # Generic (non-Azure) hosts.
        ("reranking", "https://api.cohere.com", "https://api.cohere.com/v2/rerank"),
        ("reranking", "https://api.cohere.com/v2", "https://api.cohere.com/v2/rerank"),
        ("doc_parse", "https://api.cohere.com", "https://api.cohere.com/v2/parse"),
        ("decision", "https://example.test/api", "https://example.test/api/systemone"),
        ("embedding", "https://example.test/v1", "https://example.test/v1"),
    ],
)
def test_capability_endpoint(kind, base, expected) -> None:  # type: ignore[no-untyped-def]
    assert capability_endpoint(kind, base) == expected


def test_auth_headers_azure_sends_both() -> None:
    headers = auth_headers(AZURE_ROOT, "k")
    assert headers == {"Authorization": "Bearer k", "api-key": "k"}
    assert auth_headers("https://api.cohere.com", "k") == {"Authorization": "Bearer k"}


# ---- Env resolution: canonical > deprecated alias, partial fails ----------


def test_canonical_slot_resolves() -> None:
    slot = slot_from_env("embedding", {
        "FANY_EMBEDDING_BASE_URL": AZURE_ROOT,
        "FANY_EMBEDDING_MODEL": "text-embedding-3-large",
        "FANY_EMBEDDING_API_KEY": "key",
    })
    assert slot is not None
    assert slot.model == "text-embedding-3-large"
    assert slot.endpoint() == f"{AZURE_ROOT}/openai/v1"


def test_azure_alias_resolves_and_canonical_wins() -> None:
    env = {
        "AZURE_OPENAI_RERANKING_ENDPOINT": f"{AZURE_ROOT}/providers/cohere/v2/rerank",
        "AZURE_OPENAI_RERANKING_MODEL": "Cohere-rerank-v5-fast",
        "AZURE_OPENAI_RERANKING_API_KEY": "alias-key",
    }
    slot = slot_from_env("reranking", env)
    assert slot is not None and slot.api_key == "alias-key"
    assert slot.endpoint() == f"{AZURE_ROOT}/providers/cohere/v2/rerank"
    env.update({
        "FANY_RERANKING_BASE_URL": AZURE_ROOT,
        "FANY_RERANKING_MODEL": "canonical-model",
        "FANY_RERANKING_API_KEY": "canonical-key",
    })
    slot = slot_from_env("reranking", env)
    assert slot is not None and slot.model == "canonical-model"
    assert slot.api_key == "canonical-key"


def test_doc_parse_alias_is_documentintelligence() -> None:
    slot = slot_from_env("doc_parse", {
        "AZURE_OPENAI_DOCUMENTINTELLIGENCE_ENDPOINT": AZURE_ROOT,
        "AZURE_OPENAI_DOCUMENTINTELLIGENCE_MODEL": "Cohere-parse-v5.1",
        "AZURE_OPENAI_DOCUMENTINTELLIGENCE_API_KEY": "key",
    })
    assert slot is not None
    assert slot.endpoint() == f"{AZURE_ROOT}/providers/cohere/v2/parse"


def test_unconfigured_is_none_and_partial_names_missing() -> None:
    assert slot_from_env("decision", {}) is None
    with pytest.raises(PartialSlotError) as excinfo:
        slot_from_env("decision", {"FANY_DECISION_BASE_URL": AZURE_ROOT})
    assert "FANY_DECISION_MODEL" in str(excinfo.value)
    assert "FANY_DECISION_API_KEY" in str(excinfo.value)
    with pytest.raises(PartialSlotError) as excinfo:
        slot_from_env("decision", {"AZURE_OPENAI_DECISION_ENDPOINT": AZURE_ROOT})
    assert "AZURE_OPENAI_DECISION_MODEL" in str(excinfo.value)


# ---- Settings integration ---------------------------------------------------


def test_settings_embedding_slot_wins_over_legacy(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_slot_env(monkeypatch)
    monkeypatch.setenv("LLM_EMBEDDINGS_OPENAI_BASE_URL", "https://legacy.example/v1")
    monkeypatch.setenv("LLM_EMBEDDINGS_OPENAI_MODEL", "legacy-model")
    monkeypatch.setenv("LLM_EMBEDDINGS_OPENAI_API_KEY", "legacy-key")
    monkeypatch.setenv("FANY_EMBEDDING_BASE_URL", AZURE_ROOT)
    monkeypatch.setenv("FANY_EMBEDDING_MODEL", "text-embedding-3-large")
    monkeypatch.setenv("FANY_EMBEDDING_API_KEY", "slot-key")
    settings = _NoEnvFileSettings()  # type: ignore[call-arg]
    cfg = settings.llm_category("embeddings")
    assert cfg.base_url == f"{AZURE_ROOT}/openai/v1"
    assert cfg.model == "text-embedding-3-large"
    assert cfg.api_key == "slot-key"
    slot = settings.embedding_slot()
    assert slot is not None and slot.model == "text-embedding-3-large"


def test_settings_alias_only_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_slot_env(monkeypatch)
    monkeypatch.setenv("AZURE_OPENAI_DECISION_ENDPOINT",
                       f"{AZURE_ROOT}/providers/microsoft/v1/systemone")
    monkeypatch.setenv("AZURE_OPENAI_DECISION_MODEL", "Decision-1.1")
    monkeypatch.setenv("AZURE_OPENAI_DECISION_API_KEY", "alias-key")
    settings = _NoEnvFileSettings()  # type: ignore[call-arg]
    slot = settings.decision_slot()
    assert slot is not None and slot.model == "Decision-1.1"
    assert slot.endpoint() == f"{AZURE_ROOT}/providers/microsoft/v1/systemone"
    assert settings.reranking_slot() is None
    assert settings.fany_doc_parse_fallback is True


def test_settings_partial_slot_fails_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_slot_env(monkeypatch)
    monkeypatch.setenv("FANY_RERANKING_BASE_URL", AZURE_ROOT)
    with pytest.raises(ValidationError) as excinfo:
        _NoEnvFileSettings()  # type: ignore[call-arg]
    assert "FANY_RERANKING_MODEL" in str(excinfo.value)
    assert "FANY_RERANKING_API_KEY" in str(excinfo.value)


def test_settings_azure_chat_root_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_slot_env(monkeypatch)
    monkeypatch.setenv("FANY_LLM_PRIMARY_BASE_URL", AZURE_ROOT)
    monkeypatch.setenv("FANY_LLM_PRIMARY_MODEL", "gpt-6-luna")
    monkeypatch.setenv("FANY_LLM_PRIMARY_API_KEY", "key")
    settings = _NoEnvFileSettings()  # type: ignore[call-arg]
    assert settings.llm_category("judgment").base_url == f"{AZURE_ROOT}/openai/v1"
