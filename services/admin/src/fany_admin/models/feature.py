"""Pydantic models for feature_flags + feature_flag_overrides (AGENTS_14 §2.2)."""

from __future__ import annotations

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field


class FeatureFlag(BaseModel):
    """One row from ``feature_flags``."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    description: str | None = None
    enabled_globally: bool = False
    rollout_percentage: int = Field(default=100, ge=0, le=100)
    override_count: int = 0


class FeatureListResponse(BaseModel):
    features: list[FeatureFlag]


class UpdateFeatureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled_globally: bool
    rollout_percentage: int = Field(default=100, ge=0, le=100)


class OverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


__all__ = [
    "FeatureFlag",
    "FeatureListResponse",
    "OverrideRequest",
    "UpdateFeatureRequest",
]
