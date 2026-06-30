"""Per-deal engagement model (F10).

Alongside the existing SaaS tier subscriptions, organizations can purchase
one-off deal engagements at fixed price points (basic/standard/premium).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

EngagementTier = Literal["basic", "standard", "premium"]
EngagementStatus = Literal["draft", "active", "completed", "cancelled"]

#: Fixed pricing per engagement tier (EUR cents).
ENGAGEMENT_PRICES: dict[EngagementTier, int] = {
    "basic": 450000,      # 4,500 EUR
    "standard": 1500000,  # 15,000 EUR
    "premium": 3800000,   # 38,000 EUR
}


class DealEngagement(BaseModel):
    """A per-deal engagement purchased by an organization."""

    id: str
    deal_id: str
    organization_id: str
    tier: EngagementTier
    price_eur: int  # cents
    status: EngagementStatus = "draft"
    created_at: str
    updated_at: str


class DealEngagementCreate(BaseModel):
    """Payload for creating a new deal engagement."""

    deal_id: str
    organization_id: str
    tier: EngagementTier = "basic"


class DealEngagementResponse(BaseModel):
    """API response for a single engagement."""

    engagement: DealEngagement


class DealEngagementListResponse(BaseModel):
    """API response for listing engagements."""

    engagements: list[DealEngagement]
    total: int
