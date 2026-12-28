"""Application settings — single source of truth for all env-driven config.

Validated at boot via pydantic-settings. Missing required env fails fast.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: The three task categories every LLM call routes through (PLAN §2.2).
LLM_CATEGORIES: tuple[str, ...] = ("fast_extract", "judgment", "critical_flag", "embeddings")
LLMCategory = Literal["fast_extract", "judgment", "critical_flag", "embeddings"]


class LLMCategorySettings(BaseModel):
    """Per-category OpenAI-compatible LLM endpoint config."""

    base_url: str = Field(..., description="OpenAI-compatible base URL for this category.")
    model: str = Field(..., description="Model name to use for this category.")
    api_key: str = Field(..., description="API key for this category.")


class Settings(BaseSettings):
    """Validated settings for the whole fany platform."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- LLM router ------------------------------------------------------
    # Generic OpenAI-compatible slots (preferred): each slot is a full
    # base_url + model + api_key triple, so any provider works
    # (DeepSeek, GLM/Zhipu, OpenRouter, Mistral, local vLLM/Ollama...).
    #   FANY_LLM_PRIMARY_*   -> fast_extract + judgment (+ critical_flag
    #                           when no secondary slot is configured)
    #   FANY_LLM_SECONDARY_* -> critical_flag (highest-stakes flags)
    # A configured slot takes precedence over the legacy per-category
    # LLM_<CATEGORY>_OPENAI_* vars below, which keep working unchanged
    # when no slot is set. A partially configured slot fails boot.
    fany_llm_primary_base_url: str = ""
    fany_llm_primary_model: str = ""
    fany_llm_primary_api_key: str = ""
    fany_llm_secondary_base_url: str = ""
    fany_llm_secondary_model: str = ""
    fany_llm_secondary_api_key: str = ""

    # Legacy per-category endpoints (still honoured when no slot is set).
    llm_fast_extract_openai_base_url: str = ""
    llm_fast_extract_openai_model: str = ""
    llm_fast_extract_openai_api_key: str = ""

    llm_judgment_openai_base_url: str = ""
    llm_judgment_openai_model: str = ""
    llm_judgment_openai_api_key: str = ""

    llm_critical_flag_openai_base_url: str = ""
    llm_critical_flag_openai_model: str = ""
    llm_critical_flag_openai_api_key: str = ""

    # Optional embeddings category (Cohere embed-v3 via OpenAI-compatible
    # API). Off by default (USE_COHERE_EMBED=0); the router only builds a
    # client for this category when a service actually calls
    # fany_llm.create_embeddings, so unset values do not fail boot.
    llm_embeddings_openai_base_url: str = ""
    llm_embeddings_openai_model: str = "embed-v3"
    llm_embeddings_openai_api_key: str = ""

    llm_cost_tracking_enabled: bool = True
    # Optional rate-card overrides (USD per 1k tokens).
    llm_rate_card_fast_extract_input: float | None = None
    llm_rate_card_fast_extract_output: float | None = None
    llm_rate_card_judgment_input: float | None = None
    llm_rate_card_judgment_output: float | None = None
    llm_rate_card_critical_flag_input: float | None = None
    llm_rate_card_critical_flag_output: float | None = None

    # ---- Data stores -----------------------------------------------------
    postgres_dsn: str
    falkordb_url: str
    minio_endpoint: str
    minio_root_user: str
    minio_root_password: str
    redis_url: str

    # ---- Encryption / anonymisation -------------------------------------
    document_encryption_key: str
    presidio_enabled: bool = False
    presidio_endpoint: str = "http://presidio:5000"

    # ---- Scheduler -------------------------------------------------------
    arq_scheduler_enabled: bool = True

    # ---- Observability ---------------------------------------------------
    fany_log_level: str = "INFO"
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "fany"

    # ---- Due-diligence rollout (DD M12) ---------------------------------
    # Optional workstreams stay behind env-driven flags with safe defaults:
    # only data_room + financial_dd enabled until evaluation passes.
    # Env: FANY_DILIGENCE_ENABLED_WORKSTREAMS="data_room,financial_dd,lbo_review"
    fany_diligence_enabled_workstreams: str = "data_room,financial_dd"
    # External research is off until a provider is configured and audited;
    # queries may carry the target code name only (plan §3 rule 7).
    fany_diligence_external_research_enabled: bool = False
    fany_diligence_external_research_provider: str = ""

    # ---- Mistral OCR backup (opt-in document egress) --------------------
    # Only used when Docling fails / returns near-empty text. Setting the
    # key enables it (FANY_OCR_MISTRAL_FALLBACK=false disables); document
    # bytes then go to api.mistral.ai. Empty key = fully local extraction.
    mistral_api_key: str = ""
    fany_ocr_mistral_fallback: bool = True
    mistral_ocr_model: str = "mistral-ocr-latest"

    # ---- Feature flags (used by tests) ----------------------------------
    requires_infra: bool = False
    requires_load_test: bool = False
    requires_agents_08: bool = False
    requires_chaos: bool = False

    @model_validator(mode="after")
    def _check_llm_categories(self) -> Settings:
        # Resolve generic slots first: a slot with any field set must be
        # complete (fail-closed, naming the missing env vars, never values).
        slots: dict[str, tuple[str, str, str] | None] = {}
        for slot in ("primary", "secondary"):
            values = (
                getattr(self, f"fany_llm_{slot}_base_url"),
                getattr(self, f"fany_llm_{slot}_model"),
                getattr(self, f"fany_llm_{slot}_api_key"),
            )
            if any(values) and not all(values):
                missing = [
                    f"FANY_LLM_{slot.upper()}_{name}"
                    for name, val in zip(("BASE_URL", "MODEL", "API_KEY"), values, strict=True)
                    if not val
                ]
                raise ValueError(
                    f"LLM slot {slot!r} partially configured; missing: {', '.join(missing)}"
                )
            slots[slot] = values if all(values) else None
        slot_for = {
            "fast_extract": slots["primary"],
            "judgment": slots["primary"],
            "critical_flag": slots["secondary"] or slots["primary"],
        }
        for category, slot_values in slot_for.items():
            if slot_values is not None:
                base, model, key = slot_values
                setattr(self, f"llm_{category}_openai_base_url", base)
                setattr(self, f"llm_{category}_openai_model", model)
                setattr(self, f"llm_{category}_openai_api_key", key)
        # Surface a single, friendly error if any category endpoint is missing.
        for category in LLM_CATEGORIES:
            if category == "embeddings":
                continue
            base = getattr(self, f"llm_{category}_openai_base_url")
            model = getattr(self, f"llm_{category}_openai_model")
            key = getattr(self, f"llm_{category}_openai_api_key")
            missing = [
                name
                for name, val in (("base_url", base), ("model", model), ("api_key", key))
                if not val
            ]
            if missing:
                raise ValueError(
                    f"LLM category {category!r} missing: {', '.join(missing)} "
                    "(set FANY_LLM_PRIMARY_BASE_URL/_MODEL/_API_KEY or the "
                    f"legacy LLM_{category.upper()}_OPENAI_* vars)"
                )
        if not self.document_encryption_key:
            raise ValueError("DOCUMENT_ENCRYPTION_KEY must be set")
        return self

    def diligence_enabled_workstreams(self) -> frozenset[str]:
        """Enabled DD workstreams from env config (DD M12, fail-closed).

        Unknown IDs are dropped rather than enabling anything unexpected;
        an empty/invalid value falls back to the safe base pair.
        """
        known = {"data_room", "financial_dd", "commercial_dd", "lbo_review", "spa_review"}
        parsed = {
            part.strip()
            for part in self.fany_diligence_enabled_workstreams.split(",")
            if part.strip() in known
        }
        return frozenset(parsed or {"data_room", "financial_dd"})

    def llm_category(self, category: str) -> LLMCategorySettings:
        """Return the per-category LLM config, raising for unknown categories."""
        if category not in LLM_CATEGORIES:
            raise ValueError(f"Unknown LLM category {category!r}; expected one of {LLM_CATEGORIES}")
        prefix = f"llm_{category}_openai_"
        return LLMCategorySettings(
            base_url=getattr(self, f"{prefix}base_url"),
            model=getattr(self, f"{prefix}model"),
            api_key=getattr(self, f"{prefix}api_key"),
        )

    def rate_card(self, category: str) -> tuple[float, float]:
        """Return (input_per_1k, output_per_1k) USD for a category.

        Falls back to built-in conservative defaults when env overrides unset.
        """
        defaults = {
            "fast_extract": (0.00015, 0.0006),
            "judgment": (0.0015, 0.006),
            "critical_flag": (0.005, 0.015),
            "embeddings": (0.0001, 0.0),
        }
        if category not in defaults:
            raise ValueError(f"Unknown LLM category {category!r}")
        default_in, default_out = defaults[category]
        in_rate = getattr(self, f"llm_rate_card_{category}_input")
        out_rate = getattr(self, f"llm_rate_card_{category}_output")
        return (
            default_in if in_rate is None else in_rate,
            default_out if out_rate is None else out_rate,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance, validated from env/.env."""
    return Settings()  # type: ignore[call-arg]
