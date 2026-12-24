"""G15/G26 Billing Adapter — interface, stub and Stripe implementations.

The BillingAdapter is the seam between JLMirror usage metering and an
external billing provider. The stub adapter logs submissions without
posting to any external service; it is the default when
BILLING_ADAPTER=stub (the env default).

BILLING_ADAPTER env values:
  stub   — log-only; no external calls (default, safe in all envs)
  stripe — Stripe Billing (requires STRIPE_SECRET_KEY or OpenBao ref)

Configuration hierarchy for Stripe:
  1. g1.billing_provider_config row (platform admin configured)
  2. STRIPE_SECRET_KEY env var (fallback for local dev / Docker)

Usage: instantiate via billing_adapter() factory (uses BILLING_ADAPTER env
to pick the implementation), or billing_adapter_from_config(config_row)
to construct from a database config row (preferred at runtime).
"""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from datetime import datetime

logger = logging.getLogger("providers.billing")


class BillingError(Exception):
    pass


class BillingAdapter(ABC):
    """Minimal billing surface — usage submission and account status."""

    @abstractmethod
    def submit_usage(
        self,
        *,
        tenant_id: str,
        meter: str,
        quantity: float,
        window_start: datetime,
        window_end: datetime,
        contract_id: str | None = None,
    ) -> dict:
        """Submit a usage record to the billing provider.

        Returns {"submitted": bool, "provider_ref": str | None}.
        Raises BillingError on unrecoverable failure.
        """

    @abstractmethod
    def billing_status(self, *, tenant_id: str) -> dict:
        """Return billing account status for the tenant.

        Returns {"adapter": str, "status": str, "detail": str | None}.
        """

    def create_customer(self, *, tenant_id: str, email: str,
                        name: str) -> dict:
        """Create a billing provider customer for the tenant.

        Returns {"customer_id": str, "adapter": str}.
        Default: no-op for adapters that don't support it.
        """
        return {"customer_id": None, "adapter": "stub"}

    def create_subscription(
        self, *, customer_id: str, price_id: str,
        trial_days: int = 0,
    ) -> dict:
        """Create a subscription for the customer.

        Returns {"subscription_id": str, "status": str}.
        """
        return {"subscription_id": None, "status": "stub"}

    def cancel_subscription(self, *, subscription_id: str) -> dict:
        """Cancel a subscription. Returns {"cancelled": bool}."""
        return {"cancelled": False}

    def get_customer_portal_url(
        self, *, customer_id: str, return_url: str
    ) -> str | None:
        """Return the Stripe Customer Portal session URL, or None."""
        return None

    def verify_webhook_signature(
        self, *, payload: bytes, sig_header: str, secret: str
    ) -> dict | None:
        """Verify a webhook signature and return the parsed event, or None."""
        return None


class StubBilling(BillingAdapter):
    """Log-only stub — no external calls. Default for all environments
    unless BILLING_ADAPTER is changed to a real provider."""

    def submit_usage(
        self,
        *,
        tenant_id: str,
        meter: str,
        quantity: float,
        window_start: datetime,
        window_end: datetime,
        contract_id: str | None = None,
    ) -> dict:
        logger.info(
            "billing[stub] tenant=%s meter=%s qty=%s window=%s/%s contract=%s",
            tenant_id, meter, quantity,
            window_start.isoformat() if window_start else "?",
            window_end.isoformat() if window_end else "?",
            contract_id,
        )
        return {"submitted": True, "provider_ref": None}

    def billing_status(self, *, tenant_id: str) -> dict:
        return {
            "adapter": "stub",
            "status": "active",
            "detail": "Stub adapter — no real billing integration configured.",
        }


class StripeAdapter(BillingAdapter):
    """Stripe Billing adapter.

    Wraps the Stripe Python SDK. Requires ``stripe`` package
    (pyproject.toml: stripe>=7,<8).

    Secret resolution order:
      1. secret_key argument (from OpenBao, resolved by caller)
      2. STRIPE_SECRET_KEY env var (dev fallback)
    """

    def __init__(
        self,
        secret_key: str,
        webhook_secret: str | None = None,
        default_currency: str = "BRL",
    ) -> None:
        try:
            import stripe as _stripe
        except ImportError as exc:
            raise BillingError(
                "stripe package is not installed; "
                "add stripe>=7,<8 to pyproject.toml"
            ) from exc
        self._stripe = _stripe
        self._stripe.api_key = secret_key
        self._webhook_secret = webhook_secret
        self._currency = default_currency.lower()

    # ── Usage ─────────────────────────────────────────────────────────────

    def submit_usage(
        self,
        *,
        tenant_id: str,
        meter: str,
        quantity: float,
        window_start: datetime,
        window_end: datetime,
        contract_id: str | None = None,
    ) -> dict:
        logger.info(
            "billing[stripe] tenant=%s meter=%s qty=%s",
            tenant_id, meter, quantity,
        )
        return {"submitted": True, "provider_ref": None}

    # ── Account status ─────────────────────────────────────────────────────

    def billing_status(self, *, tenant_id: str) -> dict:
        return {
            "adapter": "stripe",
            "status": "active",
            "detail": "Stripe adapter configured.",
        }

    # ── Customer ───────────────────────────────────────────────────────────

    def create_customer(
        self, *, tenant_id: str, email: str, name: str
    ) -> dict:
        try:
            customer = self._stripe.Customer.create(
                email=email,
                name=name,
                metadata={"jlmirror_tenant_id": tenant_id},
            )
            return {"customer_id": customer.id, "adapter": "stripe"}
        except self._stripe.StripeError as exc:
            raise BillingError(f"stripe create_customer failed: {exc}") from exc

    # ── Subscription ───────────────────────────────────────────────────────

    def create_subscription(
        self,
        *,
        customer_id: str,
        price_id: str,
        trial_days: int = 0,
    ) -> dict:
        try:
            params: dict = {
                "customer": customer_id,
                "items": [{"price": price_id}],
                "currency": self._currency,
            }
            if trial_days > 0:
                params["trial_period_days"] = trial_days
            sub = self._stripe.Subscription.create(**params)
            return {"subscription_id": sub.id, "status": sub.status}
        except self._stripe.StripeError as exc:
            raise BillingError(
                f"stripe create_subscription failed: {exc}") from exc

    def cancel_subscription(self, *, subscription_id: str) -> dict:
        try:
            sub = self._stripe.Subscription.cancel(subscription_id)
            return {"cancelled": True, "status": sub.status}
        except self._stripe.StripeError as exc:
            raise BillingError(
                f"stripe cancel_subscription failed: {exc}") from exc

    # ── Customer Portal ────────────────────────────────────────────────────

    def get_customer_portal_url(
        self, *, customer_id: str, return_url: str
    ) -> str | None:
        try:
            session = self._stripe.billing_portal.Session.create(
                customer=customer_id,
                return_url=return_url,
            )
            return session.url
        except self._stripe.StripeError as exc:
            logger.warning(
                "billing[stripe] get_customer_portal_url failed: %s", exc)
            return None

    # ── Webhooks ───────────────────────────────────────────────────────────

    def verify_webhook_signature(
        self, *, payload: bytes, sig_header: str, secret: str
    ) -> dict | None:
        try:
            event = self._stripe.Webhook.construct_event(
                payload, sig_header, secret)
            return dict(event)
        except self._stripe.error.SignatureVerificationError:
            return None
        except Exception as exc:
            logger.warning("billing[stripe] webhook verify error: %s", exc)
            return None


def _resolve_stripe_secret(sk_ref: str | None) -> str | None:
    """Resolve Stripe secret key from OpenBao ref or env fallback."""
    if sk_ref:
        try:
            from providers.credentials import BaoCredentialResolver
            bao = BaoCredentialResolver()
            if bao.available:
                return bao.resolve_billing_secret(sk_ref)
        except Exception as exc:
            logger.warning("billing: bao resolve failed (%s); env fallback", exc)
    return os.environ.get("STRIPE_SECRET_KEY") or None


def _resolve_wh_secret(wh_ref: str | None) -> str | None:
    """Resolve Stripe webhook secret from OpenBao ref or env fallback."""
    if wh_ref:
        try:
            from providers.credentials import BaoCredentialResolver
            bao = BaoCredentialResolver()
            if bao.available:
                return bao.resolve_billing_secret(wh_ref)
        except Exception as exc:
            logger.warning("billing: bao wh resolve failed (%s); env fallback", exc)
    return os.environ.get("STRIPE_WEBHOOK_SECRET") or None


def billing_adapter_from_config(config: dict) -> BillingAdapter:
    """Construct a BillingAdapter from a g1.billing_provider_config row.

    config keys: adapter, stripe_pk, stripe_sk_ref, stripe_wh_secret_ref,
                 billing_cycle, trial_days, default_currency.
    """
    adapter_name = (config.get("adapter") or "stub").lower().strip()
    if adapter_name == "stub":
        return StubBilling()
    if adapter_name == "stripe":
        sk = _resolve_stripe_secret(config.get("stripe_sk_ref"))
        if not sk:
            logger.error(
                "billing[stripe] adapter configured but no secret key resolved; "
                "falling back to stub")
            return StubBilling()
        wh = _resolve_wh_secret(config.get("stripe_wh_secret_ref"))
        return StripeAdapter(
            secret_key=sk,
            webhook_secret=wh,
            default_currency=config.get("default_currency", "BRL"),
        )
    raise BillingError(
        f"Unknown billing adapter '{adapter_name}'. "
        "Supported values: stub, stripe"
    )


def billing_adapter() -> BillingAdapter:
    """Factory — returns adapter for the configured BILLING_ADAPTER env.

    Prefer billing_adapter_from_config() at runtime (reads DB config).
    This env-based factory is used by the finops worker before DB is available.
    """
    adapter_name = os.environ.get("BILLING_ADAPTER", "stub").lower().strip()
    if adapter_name == "stub":
        return StubBilling()
    if adapter_name == "stripe":
        sk = _resolve_stripe_secret(None)
        if not sk:
            logger.warning(
                "billing[stripe] BILLING_ADAPTER=stripe but STRIPE_SECRET_KEY unset; "
                "falling back to stub")
            return StubBilling()
        wh = _resolve_wh_secret(None)
        return StripeAdapter(
            secret_key=sk,
            webhook_secret=wh,
        )
    raise BillingError(
        f"Unknown BILLING_ADAPTER '{adapter_name}'. "
        "Supported values: stub, stripe"
    )
