"""Per-deal engagement routes (F10)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fany_config import new_id
from fastapi import APIRouter

from fany_billing.models.engagement import (
    ENGAGEMENT_PRICES,
    DealEngagement,
    DealEngagementCreate,
    DealEngagementListResponse,
    DealEngagementResponse,
)


def build_router(engagements_store: Any) -> APIRouter:
    """Build the engagements router with injected store."""
    router = APIRouter(prefix="/billing/engagements", tags=["engagements"])

    @router.post("", response_model=DealEngagementResponse)
    def create_engagement(payload: DealEngagementCreate) -> DealEngagementResponse:
        """Create a new per-deal engagement."""
        now = datetime.now(UTC).isoformat()
        price = ENGAGEMENT_PRICES[payload.tier]
        engagement = DealEngagement(
            id=new_id(),
            deal_id=payload.deal_id,
            organization_id=payload.organization_id,
            tier=payload.tier,
            price_eur=price,
            status="draft",
            created_at=now,
            updated_at=now,
        )
        engagements_store.create_engagement(engagement)
        return DealEngagementResponse(engagement=engagement)

    @router.get("/{org_id}", response_model=DealEngagementListResponse)
    def list_engagements(org_id: str) -> DealEngagementListResponse:
        """List all engagements for an organization."""
        engagements = engagements_store.list_engagements(org_id)
        return DealEngagementListResponse(engagements=engagements, total=len(engagements))

    return router
