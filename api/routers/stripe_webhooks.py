"""G15 Stripe Webhook handler.

Receives Stripe events at POST /api/v1/stripe/webhook.
This endpoint is EXEMPT from BFF HMAC auth — Stripe's servers call it
directly, authenticated only by the Stripe-Signature header.

Events handled:
  invoice.payment_succeeded  → mark local invoice paid
  invoice.payment_failed     → mark local invoice open + log warning
  customer.subscription.deleted → mark contract suspended
  customer.subscription.updated → sync contract state
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from shared.db import db_connection

logger = logging.getLogger("api.stripe_webhooks")

router = APIRouter(prefix="/api/v1/stripe", tags=["billing"])


async def _load_billing_config() -> dict | None:
    """Read billing provider config from DB. Returns None if unavailable."""
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                "SELECT adapter, stripe_sk_ref, stripe_wh_secret_ref, "
                "stripe_pk, billing_cycle, trial_days, default_currency, "
                "portal_return_url "
                "FROM g1.billing_provider_config WHERE config_key = 'default'",
            )
            row = await cur.fetchone()
            if not row:
                return None
            cols = ["adapter", "stripe_sk_ref", "stripe_wh_secret_ref",
                    "stripe_pk", "billing_cycle", "trial_days",
                    "default_currency", "portal_return_url"]
            return dict(zip(cols, row))
    except Exception as exc:
        logger.warning("stripe_webhooks: load billing config failed: %s", exc)
        return None


async def _resolve_webhook_secret(config: dict) -> str | None:
    """Resolve the Stripe webhook secret from config (OpenBao or env)."""
    from providers.billing import _resolve_wh_secret
    return _resolve_wh_secret(config.get("stripe_wh_secret_ref"))


@router.post("/webhook")
async def stripe_webhook(request: Request) -> JSONResponse:
    """Handle Stripe webhook events.

    Authentication: Stripe-Signature HMAC-SHA256.
    This endpoint is exempt from BFF context verification (see api/main.py).
    """
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")

    config = await _load_billing_config()
    if not config or config.get("adapter") != "stripe":
        return JSONResponse(
            {"received": True, "action": "skipped",
             "reason": "stripe adapter not configured"},
            status_code=200,
        )

    wh_secret = await _resolve_webhook_secret(config)
    if not wh_secret:
        logger.error("stripe webhook: webhook secret not configured; ignoring")
        return JSONResponse({"received": True, "action": "skipped"}, status_code=200)

    # Verify signature
    try:
        import stripe
        event = stripe.Webhook.construct_event(payload, sig_header, wh_secret)
    except Exception as exc:
        logger.warning("stripe webhook: signature verification failed: %s", exc)
        raise HTTPException(status_code=400, detail="invalid signature")

    event_type = event.get("type", "")
    event_id = event.get("id", "")
    logger.info("stripe webhook: event_type=%s id=%s", event_type, event_id)

    try:
        if event_type == "invoice.payment_succeeded":
            await _handle_invoice_paid(event)
        elif event_type == "invoice.payment_failed":
            await _handle_invoice_failed(event)
        elif event_type == "customer.subscription.deleted":
            await _handle_subscription_deleted(event)
        elif event_type == "customer.subscription.updated":
            await _handle_subscription_updated(event)
        else:
            logger.debug("stripe webhook: unhandled event type %s", event_type)
    except Exception as exc:
        logger.error(
            "stripe webhook: handler error for %s/%s: %s",
            event_type, event_id, exc, exc_info=True,
        )
        return JSONResponse(
            {"received": True, "error": str(exc)}, status_code=500)

    return JSONResponse({"received": True, "event_type": event_type}, status_code=200)


async def _stripe_customer_to_tenant(customer_id: str) -> str | None:
    """Look up tenant_id from Stripe customer_id via tenants table."""
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                "SELECT tenant_id FROM g1.tenants "
                "WHERE stripe_customer_id = %s LIMIT 1",
                (customer_id,),
            )
            row = await cur.fetchone()
            return row[0] if row else None
    except Exception:
        return None


async def _handle_invoice_paid(event: dict) -> None:
    stripe_invoice = event.get("data", {}).get("object", {})
    metadata = stripe_invoice.get("metadata", {})
    invoice_id = metadata.get("jlmirror_invoice_id")
    if not invoice_id:
        logger.info("stripe invoice.paid: no jlmirror_invoice_id in metadata; skipping")
        return
    async with db_connection() as conn:
        await conn.execute(
            "UPDATE g1.billing_invoice "
            "SET status='paid', paid_at=now(), updated_at=now(), "
            "    stripe_invoice_id=%s "
            "WHERE invoice_id=%s AND status IN ('draft','open')",
            (stripe_invoice.get("id"), invoice_id),
        )
        await conn.commit()
    logger.info("stripe invoice.paid: marked invoice %s as paid", invoice_id)


async def _handle_invoice_failed(event: dict) -> None:
    stripe_invoice = event.get("data", {}).get("object", {})
    metadata = stripe_invoice.get("metadata", {})
    invoice_id = metadata.get("jlmirror_invoice_id")
    if not invoice_id:
        return
    logger.warning(
        "stripe invoice.payment_failed: invoice_id=%s stripe_id=%s",
        invoice_id, stripe_invoice.get("id"),
    )
    async with db_connection() as conn:
        await conn.execute(
            "UPDATE g1.billing_invoice "
            "SET status='open', updated_at=now() "
            "WHERE invoice_id=%s AND status='draft'",
            (invoice_id,),
        )
        await conn.commit()


async def _handle_subscription_deleted(event: dict) -> None:
    sub = event.get("data", {}).get("object", {})
    metadata = sub.get("metadata", {})
    tenant_id = metadata.get("jlmirror_tenant_id")
    if not tenant_id:
        logger.info("stripe sub.deleted: no tenant_id in metadata; skipping")
        return
    async with db_connection() as conn:
        await conn.execute(
            "UPDATE g1.contracts c "
            "SET state='suspended' "
            "FROM g1.commercial_accounts ca "
            "JOIN g1.tenants t ON t.organization_id = ca.organization_id "
            "WHERE c.account_id = ca.account_id "
            "  AND t.tenant_id = %s AND c.state = 'active' "
            "  AND c.effective_until IS NULL",
            (tenant_id,),
        )
        await conn.commit()
    logger.warning(
        "stripe sub.deleted: suspended active contracts for tenant %s", tenant_id)


async def _handle_subscription_updated(event: dict) -> None:
    sub = event.get("data", {}).get("object", {})
    new_status = sub.get("status", "")
    metadata = sub.get("metadata", {})
    tenant_id = metadata.get("jlmirror_tenant_id")
    if not tenant_id:
        return
    logger.info(
        "stripe sub.updated: tenant=%s new_status=%s", tenant_id, new_status)
    if new_status in ("active", "trialing"):
        async with db_connection() as conn:
            await conn.execute(
                "UPDATE g1.contracts c "
                "SET state='active' "
                "FROM g1.commercial_accounts ca "
                "JOIN g1.tenants t ON t.organization_id = ca.organization_id "
                "WHERE c.account_id = ca.account_id "
                "  AND t.tenant_id = %s AND c.state = 'suspended'",
                (tenant_id,),
            )
            await conn.commit()
