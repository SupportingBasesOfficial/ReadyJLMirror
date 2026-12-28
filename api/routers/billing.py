"""G26 Billing — invoice management and usage-based billing summary.

Adapter status: GET /api/v1/billing/status
Invoices:       GET/POST /api/v1/billing/invoices
                GET /api/v1/billing/invoices/{id}
                POST /api/v1/billing/invoices/{id}/void
Summary:        GET /api/v1/billing/summary
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field

from shared import access
from shared.audit import record_audit_event
from shared.db import db_connection, db_tenant_connection

router = APIRouter(prefix="/api/v1/billing", tags=["billing"])

_VALID_CURRENCIES = {"BRL", "USD", "EUR"}
_VALID_STATUSES = {"draft", "open", "paid", "void"}


def _require_tenant(request: Request) -> str:
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    tid = ctx.get("tenant_id")
    if not tid:
        raise HTTPException(status_code=403, detail="tenant context required")
    return tid


async def _require_admin(request: Request) -> tuple[str, str]:
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    principal_id = ctx.get("principal_id")
    tenant_id = ctx.get("tenant_id")
    if not principal_id or not tenant_id:
        raise HTTPException(status_code=403, detail="tenant context required")
    async with db_connection() as conn:
        perms = await access.effective_permissions(conn, principal_id, tenant_id)
    if "tenant:admin" not in perms:
        raise HTTPException(status_code=403, detail="tenant:admin required")
    return principal_id, tenant_id


# ── Adapter status ─────────────────────────────────────────────────────────────

@router.get("/status")
async def billing_status(request: Request) -> dict:
    """Return the configured billing adapter and its current status."""
    adapter_name = os.environ.get("BILLING_ADAPTER", "stub").lower().strip()
    return {
        "adapter": adapter_name,
        "status": "active",
        "detail": (
            "Stub adapter — usage is metered locally, no external billing provider."
            if adapter_name == "stub"
            else f"Adapter '{adapter_name}' configured."
        ),
    }


# ── Invoices ───────────────────────────────────────────────────────────────────

class InvoiceCreate(BaseModel):
    period_start: str               # ISO 8601 timestamp
    period_end: str
    amount_cents: int = 0
    currency: str = "BRL"
    line_items: list[dict] = []
    due_at: Optional[str] = None


@router.get("/invoices")
async def list_invoices(
    request: Request,
    inv_status: Optional[str] = None,
    limit: int = 50,
) -> list:
    tenant_id = _require_tenant(request)
    if inv_status and inv_status not in _VALID_STATUSES:
        raise HTTPException(status_code=422,
                            detail=f"status must be one of {sorted(_VALID_STATUSES)}")
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="limit must be 1-200")

    base = """
        SELECT invoice_id, account_id, period_start, period_end,
               amount_cents, currency, status, due_at, paid_at, created_at
          FROM g1.billing_invoice
         WHERE tenant_id = %s
    """
    params: list = [tenant_id]
    if inv_status:
        base += " AND status = %s"
        params.append(inv_status)
    base += " ORDER BY period_end DESC LIMIT %s"
    params.append(limit)

    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(base, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
async def create_invoice(request: Request, body: InvoiceCreate) -> dict:
    principal_id, tenant_id = await _require_admin(request)

    if body.currency not in _VALID_CURRENCIES:
        raise HTTPException(status_code=422,
                            detail=f"currency must be one of {sorted(_VALID_CURRENCIES)}")
    if body.amount_cents < 0:
        raise HTTPException(status_code=422, detail="amount_cents must be >= 0")

    try:
        period_start = datetime.fromisoformat(body.period_start.replace("Z", "+00:00"))
        period_end = datetime.fromisoformat(body.period_end.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"invalid ISO date: {exc}") from exc
    if period_end <= period_start:
        raise HTTPException(status_code=422, detail="period_end must be after period_start")

    due_at = None
    if body.due_at:
        try:
            due_at = datetime.fromisoformat(body.due_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"invalid due_at: {exc}") from exc

    invoice_id = f"inv:{uuid.uuid4()}"
    async with db_tenant_connection(tenant_id) as conn:
        await conn.execute(
            """
            INSERT INTO g1.billing_invoice
                (invoice_id, tenant_id, period_start, period_end,
                 amount_cents, currency, line_items, due_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (invoice_id, tenant_id, period_start, period_end,
             body.amount_cents, body.currency,
             json.dumps(body.line_items), due_at),
        )
        await record_audit_event(
            conn, tenant_id,
            action="billing.invoice.created",
            actor_kind="principal", actor_id=principal_id,
            subject_type="billing_invoice", subject_id=invoice_id,
            detail={"amount_cents": body.amount_cents, "currency": body.currency},
        )
        await conn.commit()
    return {"invoice_id": invoice_id, "status": "draft",
            "amount_cents": body.amount_cents, "currency": body.currency}


@router.get("/invoices/{invoice_id}")
async def get_invoice(request: Request, invoice_id: str) -> dict:
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            """
            SELECT invoice_id, account_id, period_start, period_end,
                   amount_cents, currency, status, line_items,
                   due_at, paid_at, created_at, updated_at
              FROM g1.billing_invoice
             WHERE tenant_id=%s AND invoice_id=%s
            """,
            (tenant_id, invoice_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="invoice not found")
    cols = ["invoice_id", "account_id", "period_start", "period_end",
            "amount_cents", "currency", "status", "line_items",
            "due_at", "paid_at", "created_at", "updated_at"]
    data = dict(zip(cols, row))
    # Ensure line_items is a list (psycopg may return dict or str)
    if isinstance(data["line_items"], str):
        data["line_items"] = json.loads(data["line_items"])
    return data


@router.post("/invoices/{invoice_id}/mark-paid")
async def mark_invoice_paid(request: Request, invoice_id: str) -> dict:
    principal_id, tenant_id = await _require_admin(request)
    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            "SELECT status FROM g1.billing_invoice "
            "WHERE tenant_id=%s AND invoice_id=%s",
            (tenant_id, invoice_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        if row[0] not in ("draft", "open"):
            raise HTTPException(status_code=409,
                                detail=f"cannot mark a '{row[0]}' invoice as paid")
        await conn.execute(
            "UPDATE g1.billing_invoice "
            "SET status='paid', paid_at=now(), updated_at=now() "
            "WHERE invoice_id=%s AND tenant_id=%s",
            (invoice_id, tenant_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="billing.invoice.paid",
            actor_kind="principal", actor_id=principal_id,
            subject_type="billing_invoice", subject_id=invoice_id,
            detail={},
        )
        await conn.commit()
    return {"invoice_id": invoice_id, "status": "paid"}


@router.post("/invoices/{invoice_id}/void")
async def void_invoice(request: Request, invoice_id: str) -> dict:
    principal_id, tenant_id = await _require_admin(request)
    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            "SELECT status FROM g1.billing_invoice "
            "WHERE tenant_id=%s AND invoice_id=%s",
            (tenant_id, invoice_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="invoice not found")
        if row[0] == "paid":
            raise HTTPException(status_code=409, detail="cannot void a paid invoice")
        if row[0] == "void":
            raise HTTPException(status_code=409, detail="invoice is already void")
        await conn.execute(
            "UPDATE g1.billing_invoice "
            "SET status='void', updated_at=now() "
            "WHERE invoice_id=%s AND tenant_id=%s",
            (invoice_id, tenant_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="billing.invoice.voided",
            actor_kind="principal", actor_id=principal_id,
            subject_type="billing_invoice", subject_id=invoice_id,
            detail={},
        )
        await conn.commit()
    return {"invoice_id": invoice_id, "status": "void"}


# ── Billing summary ────────────────────────────────────────────────────────────

@router.get("/summary")
async def billing_summary(request: Request) -> dict:
    """Return billing summary: open invoices + current-month usage meters."""
    tenant_id = _require_tenant(request)

    async with db_tenant_connection(tenant_id) as conn:
        # Open / unpaid invoices total
        inv_cur = await conn.execute(
            """
            SELECT COUNT(*) AS open_count,
                   COALESCE(SUM(amount_cents), 0) AS open_amount_cents,
                   currency
              FROM g1.billing_invoice
             WHERE tenant_id=%s AND status IN ('draft', 'open')
             GROUP BY currency
            """,
            (tenant_id,),
        )
        open_invoices = [
            {"count": r[0], "amount_cents": r[1], "currency": r[2]}
            for r in await inv_cur.fetchall()
        ]

        # Current-month usage
        usage_cur = await conn.execute(
            """
            SELECT meter,
                   SUM(quantity)   AS total_quantity,
                   MIN(window_start) AS since
              FROM g1.usage_meters
             WHERE tenant_id=%s
               AND window_start >= date_trunc('month', now())
             GROUP BY meter
             ORDER BY meter
            """,
            (tenant_id,),
        )
        usage = [
            {"meter": r[0], "total_quantity": float(r[1]),
             "since": r[2].isoformat() if r[2] else None}
            for r in await usage_cur.fetchall()
        ]

        # Last paid invoice
        last_cur = await conn.execute(
            """
            SELECT invoice_id, amount_cents, currency, paid_at
              FROM g1.billing_invoice
             WHERE tenant_id=%s AND status='paid'
             ORDER BY paid_at DESC LIMIT 1
            """,
            (tenant_id,),
        )
        last_paid_row = await last_cur.fetchone()
        last_paid = None
        if last_paid_row:
            last_paid = {
                "invoice_id": last_paid_row[0],
                "amount_cents": last_paid_row[1],
                "currency": last_paid_row[2],
                "paid_at": last_paid_row[3].isoformat() if last_paid_row[3] else None,
            }

    adapter_name = os.environ.get("BILLING_ADAPTER", "stub").lower()
    return {
        "adapter": adapter_name,
        "open_invoices": open_invoices,
        "current_month_usage": usage,
        "last_paid_invoice": last_paid,
    }


# ── Tenant plan info ───────────────────────────────────────────────────────────

@router.get("/plan")
async def tenant_plan(request: Request) -> dict:
    """Return the tenant's current plan, capabilities and quota limits."""
    tenant_id = _require_tenant(request)

    async with db_connection() as conn:
        # Resolve plan via tenants → organizations → commercial_accounts → contracts
        cur = await conn.execute(
            """
            SELECT c.contract_id, c.plan_ref, c.state,
                   c.effective_from, c.effective_until,
                   p.display_name, p.description, p.price_monthly, p.price_currency
              FROM g1.tenants t
              JOIN g1.commercial_accounts ca
                   ON ca.organization_id = t.organization_id
              JOIN g1.contracts c ON c.account_id = ca.account_id
              LEFT JOIN g1.plans p ON p.plan_id = c.plan_ref
             WHERE t.tenant_id = %s AND c.state = 'active'
             ORDER BY c.effective_from DESC
             LIMIT 1
            """,
            (tenant_id,),
        )
        row = await cur.fetchone()
        if not row:
            return {"plan": None, "capabilities": [], "quotas": {}}

        contract_id, plan_ref, state, eff_from, eff_until, \
            plan_name, plan_desc, price_monthly, price_currency = row

        caps_cur = await conn.execute(
            "SELECT capability FROM g1.plan_capabilities WHERE plan_id = %s",
            (plan_ref,),
        )
        capabilities = [r[0] for r in await caps_cur.fetchall()]

        quotas_cur = await conn.execute(
            "SELECT quota_key, quota_value FROM g1.plan_quotas WHERE plan_id = %s",
            (plan_ref,),
        )
        quotas = {r[0]: r[1] for r in await quotas_cur.fetchall()}

    return {
        "plan": {
            "contract_id": contract_id,
            "plan_ref": plan_ref,
            "display_name": plan_name or plan_ref,
            "description": plan_desc,
            "state": state,
            "effective_from": eff_from.isoformat() if eff_from else None,
            "effective_until": eff_until.isoformat() if eff_until else None,
            "price_monthly": float(price_monthly) if price_monthly else None,
            "price_currency": price_currency,
        },
        "capabilities": capabilities,
        "quotas": quotas,
    }


# ── Quota utilization ──────────────────────────────────────────────────────────

@router.get("/quota-status")
async def tenant_quota_status(request: Request) -> dict:
    """Return current quota utilization vs plan limits for the tenant."""
    tenant_id = _require_tenant(request)

    async with db_connection() as conn:
        # Get plan quotas
        cur = await conn.execute(
            """
            SELECT pq.quota_key, pq.quota_value
              FROM g1.tenants t
              JOIN g1.commercial_accounts ca
                   ON ca.organization_id = t.organization_id
              JOIN g1.contracts c ON c.account_id = ca.account_id
              JOIN g1.plan_quotas pq ON pq.plan_id = c.plan_ref
             WHERE t.tenant_id = %s AND c.state = 'active'
             ORDER BY c.effective_from DESC
            """,
            (tenant_id,),
        )
        quota_limits = {r[0]: r[1] for r in await cur.fetchall()}

        # Get current usage meters (most recent window per meter)
        usage_cur = await conn.execute(
            """
            SELECT meter, SUM(quantity) AS total
              FROM g1.usage_meters
             WHERE tenant_id = %s
               AND window_start >= date_trunc('month', now())
             GROUP BY meter
            """,
            (tenant_id,),
        )
        usage_now = {r[0]: float(r[1]) for r in await usage_cur.fetchall()}

    result = []
    # Map meter names to quota keys where possible
    _METER_TO_QUOTA = {
        "devices": "max_devices",
        "monitors": "max_monitors",
        "users": "max_users",
        "agents": "max_agents",
    }
    for meter, used in usage_now.items():
        quota_key = _METER_TO_QUOTA.get(meter, f"max_{meter}")
        limit = quota_limits.get(quota_key)
        result.append({
            "meter": meter,
            "quota_key": quota_key,
            "used": used,
            "limit": int(limit) if limit is not None else None,
            "unlimited": (limit is None or int(limit) == -1),
            "pct": (
                round(used / int(limit) * 100, 1)
                if limit and int(limit) > 0 else None
            ),
        })

    return {"tenant_id": tenant_id, "quota_status": result, "limits": quota_limits}


# ── Stripe Customer Portal ─────────────────────────────────────────────────────

@router.get("/portal")
async def tenant_billing_portal(request: Request) -> dict:
    """Return a Stripe Customer Portal URL for the authenticated tenant."""
    tenant_id = _require_tenant(request)

    # Load billing config from DB
    async with db_connection() as conn:
        cfg_cur = await conn.execute(
            "SELECT adapter, stripe_sk_ref, stripe_wh_secret_ref, "
            "default_currency, portal_return_url "
            "FROM g1.billing_provider_config WHERE config_key='default'",
        )
        cfg_row = await cfg_cur.fetchone()
        if not cfg_row or cfg_row[0] != "stripe":
            return {"portal_url": None, "reason": "stripe adapter not configured"}

        cfg = {
            "adapter": cfg_row[0],
            "stripe_sk_ref": cfg_row[1],
            "stripe_wh_secret_ref": cfg_row[2],
            "default_currency": cfg_row[3],
        }
        return_url = cfg_row[4] or "/"

        # Get tenant's Stripe customer ID
        t_cur = await conn.execute(
            "SELECT stripe_customer_id FROM g1.tenants WHERE tenant_id=%s",
            (tenant_id,),
        )
        t_row = await t_cur.fetchone()

    customer_id = t_row[0] if t_row else None
    if not customer_id:
        return {"portal_url": None, "reason": "no stripe customer linked"}

    from providers.billing import billing_adapter_from_config
    adapter = billing_adapter_from_config(cfg)
    url = adapter.get_customer_portal_url(
        customer_id=customer_id,
        return_url=return_url,
    )
    return {"portal_url": url}


# ── Stripe Customer provision ──────────────────────────────────────────────────

class StripeCustomerCreate(BaseModel):
    tenant_id: str = Field(..., max_length=255)
    email: EmailStr
    name: str = Field(..., max_length=255)
    price_id: Optional[str] = Field(None, max_length=255)  # Stripe Price ID for subscription


@router.post("/stripe/provision-customer")
async def provision_stripe_customer(
    request: Request, body: StripeCustomerCreate
) -> dict:
    """Platform admin: create Stripe customer + subscription for a tenant.

    Called by platform admin when onboarding a new paying tenant.
    tenant_id comes from body because this is a cross-tenant platform op.
    """
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    principal_id = ctx.get("principal_id")
    if not principal_id:
        raise HTTPException(status_code=403, detail="authenticated context required")

    # Require platform admin role
    async with db_connection() as conn:
        pa_cur = await conn.execute(
            "SELECT 1 FROM g1.principals WHERE principal_id=%s AND kind='platform_admin_principal'",
            (principal_id,),
        )
        if not await pa_cur.fetchone():
            raise HTTPException(status_code=403, detail="platform admin required")

        cfg_cur = await conn.execute(
            "SELECT adapter, stripe_sk_ref, stripe_wh_secret_ref, "
            "trial_days, default_currency "
            "FROM g1.billing_provider_config WHERE config_key='default'",
        )
        cfg_row = await cfg_cur.fetchone()

    if not cfg_row or cfg_row[0] != "stripe":
        raise HTTPException(status_code=409, detail="stripe adapter not configured")

    cfg = {
        "adapter": cfg_row[0],
        "stripe_sk_ref": cfg_row[1],
        "stripe_wh_secret_ref": cfg_row[2],
        "trial_days": cfg_row[3],
        "default_currency": cfg_row[4],
    }

    from providers.billing import billing_adapter_from_config
    adapter = billing_adapter_from_config(cfg)

    result = adapter.create_customer(
        tenant_id=body.tenant_id,
        email=body.email,
        name=body.name,
    )
    customer_id = result.get("customer_id")
    if not customer_id:
        raise HTTPException(status_code=502, detail="stripe customer creation failed")

    subscription_id = None
    if body.price_id:
        sub = adapter.create_subscription(
            customer_id=customer_id,
            price_id=body.price_id,
            trial_days=cfg.get("trial_days", 0),
        )
        subscription_id = sub.get("subscription_id")

    # Persist customer/subscription refs on tenant row
    async with db_connection() as conn:
        await conn.execute(
            "UPDATE g1.tenants SET stripe_customer_id=%s, stripe_subscription_id=%s "
            "WHERE tenant_id=%s",
            (customer_id, subscription_id, body.tenant_id),
        )
        await conn.commit()
        await record_audit_event(
            conn, body.tenant_id,
            action="billing.stripe_customer.provisioned",
            actor_kind="principal", actor_id=principal_id,
            subject_type="tenant", subject_id=body.tenant_id,
            detail={"stripe_customer_id": customer_id,
                    "has_subscription": subscription_id is not None},
        )
        await conn.commit()

    return {
        "tenant_id": body.tenant_id,
        "stripe_customer_id": customer_id,
        "stripe_subscription_id": subscription_id,
    }
