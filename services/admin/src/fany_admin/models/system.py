"""Pydantic models for the system configuration endpoints (AGENTS_14 §2.3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ServiceStatus = Literal["healthy", "degraded", "down", "configured", "unhealthy"]


class ServiceHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    status: ServiceStatus
    last_check: str
    latency_ms: int


class SystemStatusResponse(BaseModel):
    services: list[ServiceHealth]
    overall: ServiceStatus


class StorageUsageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_bytes: int
    used_bytes: int
    available_bytes: int
    by_type: dict[str, int]


class LLMProvider(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    category: str
    status: ServiceStatus
    last_success: str | None = None
    error_rate_pct: float = 0.0
    # FULL_REVIEW_1 D2: real probe results (present when LLM_HEALTH_PROBE_ENABLED).
    latency_ms: int = 0
    base_url: str | None = None
    prd_routing: bool | None = None


class LLMProvidersResponse(BaseModel):
    providers: list[LLMProvider]


class MaintenanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    message: str = ""
    estimated_duration_minutes: int = Field(default=0, ge=0)


class MaintenanceState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    message: str
    estimated_duration_minutes: int
    updated_at: str


__all__ = [
    "LLMProvider",
    "LLMProvidersResponse",
    "MaintenanceRequest",
    "MaintenanceState",
    "ServiceHealth",
    "ServiceStatus",
    "StorageUsageResponse",
    "SystemStatusResponse",
]
