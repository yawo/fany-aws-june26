"""Pydantic models for the organizations + license_tiers tables (AGENTS_14 §2.2)."""

from __future__ import annotations

from typing import Literal

from fany_config import ULID
from pydantic import BaseModel, ConfigDict, Field

LicenseTier = Literal["starter", "professional", "enterprise"]


class Organization(BaseModel):
    """One row from the ``organizations`` table (PLAN_ADDITION_1 §2.2)."""

    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: str
    license_tier: LicenseTier = "starter"
    deal_credits_remaining: int = 0
    deal_count: int = 0
    user_count: int = 0
    created_at: str


class CreateOrganizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    license_tier: LicenseTier = "starter"
    initial_credits: int = Field(default=3, ge=0)


class CreateOrganizationResponse(BaseModel):
    id: ULID


class UpdateOrganizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str


class CreditsOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["set", "add", "subtract"]
    amount: int = Field(ge=0)
    reason: str = Field(min_length=1)


class CreditsAdjustResponse(BaseModel):
    previous_credits: int
    new_credits: int


class UpdateTierRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: LicenseTier


class OrganizationListResponse(BaseModel):
    organizations: list[Organization]
    total: int


class TierFeatures(BaseModel):
    """Feature matrix for a license tier (AGENTS_14 §2.3)."""

    model_config = ConfigDict(extra="allow")

    portfolio_monitoring: bool = False
    dcf_model: bool = False
    lbo_model: bool = False
    sso: bool = False
    max_users: int = 1


class LicenseTierRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: ULID
    name: LicenseTier
    monthly_price_cents: int
    included_deals: int
    overage_price_cents: int
    features: TierFeatures


class LicenseTiersResponse(BaseModel):
    tiers: list[LicenseTierRow]


class UpdateTierConfigRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monthly_price_cents: int = Field(ge=0)
    included_deals: int = Field(ge=0)
    overage_price_cents: int = Field(ge=0)
    features: TierFeatures


__all__ = [
    "CreateOrganizationRequest",
    "CreateOrganizationResponse",
    "CreditsAdjustResponse",
    "CreditsOperation",
    "LicenseTier",
    "LicenseTierRow",
    "LicenseTiersResponse",
    "Organization",
    "OrganizationListResponse",
    "TierFeatures",
    "UpdateOrganizationRequest",
    "UpdateTierConfigRequest",
    "UpdateTierRequest",
]
