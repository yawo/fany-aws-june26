"""Stripe webhook routes (AGENTS_16 §2.5 + §2.6).

``POST /billing/webhooks/stripe`` — verify the signature, dispatch the event.

The signature is verified via the Stripe client (the single seam); the webhook
service dispatches the verified event to the right service-layer handler. The
route returns ``{"received": True}`` on success and 400 on a bad signature /
payload (AGENTS_16 success criterion: "Stripe signatures always verified").
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from fany_billing.services import WebhookService
from fany_billing.services.stripe_client import StripeClient

log = logging.getLogger("fany_billing.webhooks")


def build_router(stripe: StripeClient, webhooks: WebhookService) -> APIRouter:
    router = APIRouter(prefix="/billing/webhooks", tags=["billing-webhooks"])

    @router.post("/stripe")
    async def handle_stripe_webhook(request: Request) -> Response:
        payload = await request.body()
        sig = request.headers.get("stripe-signature", "")
        try:
            event = stripe.construct_webhook_event(payload=payload, signature=sig)
        except ValueError as exc:
            log.warning("stripe webhook rejected: %s", exc)
            raise HTTPException(status_code=400, detail="invalid signature") from exc
        except Exception as exc:
            log.warning("stripe webhook construct failed: %s", exc)
            raise HTTPException(status_code=400, detail="invalid payload") from exc
        result = webhooks.handle(event)
        return Response(
            content=__import__("json").dumps(result),
            media_type="application/json",
            status_code=200,
        )

    return router


def _dumps(obj: dict[str, Any]) -> str:
    import json

    return json.dumps(obj)


__all__ = ["build_router"]
