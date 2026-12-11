"""Stripe test-mode Checkout and success-URL payment confirmation."""
from __future__ import annotations

import logging
from typing import Any

import stripe
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import config
from app import database as db
from app import domain_schema as ds
from app.orchestration.engine import confirm_and_dispatch

router = APIRouter(tags=["payments"])
logger = logging.getLogger("ai_coffee.payments")


class StripeConfirmIn(BaseModel):
    session_id: str = Field(..., min_length=8, max_length=255)


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return value.to_dict()


def _stripe_error(exc: stripe.StripeError | None = None) -> HTTPException:
    detail = "Stripe Checkout is temporarily unavailable. Please try again."
    if exc:
        diagnostics = [type(exc).__name__]
        http_status = getattr(exc, "http_status", None)
        if isinstance(http_status, int):
            diagnostics.append(f"Stripe HTTP {http_status}")
        request_id = getattr(exc, "request_id", None)
        if isinstance(request_id, str) and request_id:
            diagnostics.append(f"request_id={request_id}")
        detail = f"{detail} ({'; '.join(diagnostics)})."
    return HTTPException(
        status_code=502,
        detail=detail,
    )


@router.get("/api/payments/stripe/status")
def api_stripe_status():
    return {
        "configured": config.stripe_configured(),
        "mode": "test" if config.STRIPE_SECRET_KEY.startswith("sk_test_") else "unconfigured",
        "currency": config.STRIPE_CURRENCY,
        "confirmation_mode": "success_url",
    }


@router.post("/api/customer/orders/{order_id}/stripe-checkout")
def api_create_stripe_checkout(order_id: int):
    if not config.stripe_configured():
        raise HTTPException(
            status_code=503,
            detail="A Stripe test Secret Key must be configured in the backend .env.",
        )

    try:
        order = db.get_customer_order(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if order["status"] != "pending_payment":
        raise HTTPException(status_code=409, detail="This order is not awaiting payment.")
    if order.get("payment_method") != "Stripe":
        raise HTTPException(status_code=409, detail="This order was not created for Stripe payment.")

    amount = round(float(order["total"]) * 100)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="The order total must be greater than zero.")
    if "{CHECKOUT_SESSION_ID}" not in config.STRIPE_SUCCESS_URL:
        raise HTTPException(
            status_code=500,
            detail="STRIPE_SUCCESS_URL must include {CHECKOUT_SESSION_ID}.",
        )

    key = f"stripe_checkout_order_{order_id}"
    cached = ds.idempotency_get(key)
    idempotency_key = f"cafe-order-{order_id}-v2"
    if cached:
        try:
            previous = _as_dict(
                stripe.checkout.Session.retrieve(
                    cached["session_id"],
                    api_key=config.STRIPE_SECRET_KEY,
                )
            )
        except stripe.StripeError as exc:
            logger.exception("Could not retrieve prior Stripe session for order_id=%s", order_id)
            raise _stripe_error(exc)

        if previous.get("status") == "open" and previous.get("url"):
            return {
                "checkout_url": previous["url"],
                "session_id": previous["id"],
                "reused": True,
            }
        if previous.get("status") == "complete":
            raise HTTPException(
                status_code=409,
                detail="Payment is processing. Refresh the order status shortly.",
            )
        idempotency_key = f"cafe-order-{order_id}-retry-v2-{cached['session_id']}"

    try:
        session = _as_dict(
            stripe.checkout.Session.create(
                mode="payment",
                allowed_payment_method_types=["card"],
                line_items=[
                    {
                        "price_data": {
                            "currency": config.STRIPE_CURRENCY,
                            "product_data": {"name": f"AI Coffee order {order['order_no']}"},
                            "unit_amount": amount,
                        },
                        "quantity": 1,
                    }
                ],
                client_reference_id=str(order_id),
                metadata={
                    "order_id": str(order_id),
                    "expected_amount": str(amount),
                    "currency": config.STRIPE_CURRENCY,
                },
                success_url=config.STRIPE_SUCCESS_URL,
                cancel_url=config.STRIPE_CANCEL_URL,
                idempotency_key=idempotency_key,
                api_key=config.STRIPE_SECRET_KEY,
            )
        )
    except stripe.StripeError as exc:
        logger.exception("Stripe Checkout creation failed for order_id=%s", order_id)
        raise _stripe_error(exc)

    checkout_url = session.get("url")
    session_id = session.get("id")
    if not checkout_url or not session_id:
        logger.error("Stripe returned an incomplete Checkout session for order_id=%s", order_id)
        raise _stripe_error()

    ds.idempotency_put(
        key,
        {"session_id": session_id, "amount": amount},
    )
    return {"checkout_url": checkout_url, "session_id": session_id, "reused": False}


async def _confirm_paid_session(session: dict[str, Any]) -> dict[str, Any]:
    if session.get("livemode") is not False or session.get("mode") != "payment":
        raise HTTPException(status_code=400, detail="Only Stripe test-mode payment sessions are accepted.")
    if session.get("payment_status") != "paid":
        raise HTTPException(status_code=409, detail="Stripe has not confirmed payment for this session.")

    metadata = session.get("metadata") or {}
    try:
        order_id = int(metadata.get("order_id"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Stripe session is missing a valid order reference.") from exc
    if session.get("client_reference_id") != str(order_id):
        raise HTTPException(status_code=400, detail="Stripe session reference does not match order metadata.")

    try:
        order = db.get_customer_order(order_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Stripe session references an unknown order.") from exc

    checkout_record = ds.idempotency_get(f"stripe_checkout_order_{order_id}")
    if not checkout_record or checkout_record.get("session_id") != session.get("id"):
        raise HTTPException(status_code=400, detail="Stripe session does not match this order's Checkout session.")
    if order.get("payment_method") != "Stripe":
        raise HTTPException(status_code=409, detail="Order was not created for Stripe payment.")

    expected_amount = round(float(order["total"]) * 100)
    if (
        session.get("amount_total") != expected_amount
        or str(session.get("currency") or "").lower() != config.STRIPE_CURRENCY
        or metadata.get("expected_amount") != str(expected_amount)
        or metadata.get("currency") != config.STRIPE_CURRENCY
    ):
        raise HTTPException(status_code=400, detail="Stripe payment amount or currency does not match the order.")

    if order["status"] != "pending_payment":
        if order.get("payment_method") == "Stripe" and order["status"] in (
            "paid",
            "preparing",
            "ready",
            "completed",
        ):
            return {
                "confirmed": True,
                "already_processed": True,
                "order": order,
            }
        raise HTTPException(status_code=409, detail="Order is not in a payable state.")

    try:
        db.pay_customer_order(order_id, "Stripe")
    except ValueError as exc:
        latest = db.get_customer_order(order_id)
        if latest.get("payment_method") == "Stripe" and latest["status"] in (
            "paid",
            "preparing",
            "ready",
            "completed",
        ):
            return {
                "confirmed": True,
                "already_processed": True,
                "order": latest,
            }
        raise HTTPException(status_code=409, detail="Could not apply Stripe payment to this order.") from exc

    dispatch_error = False
    if config.ORCH_AUTO_DISPATCH_ON_PAY:
        try:
            await confirm_and_dispatch(order_id)
        except Exception:
            dispatch_error = True
            logger.exception("Stripe payment succeeded but order dispatch failed order_id=%s", order_id)

    return {
        "confirmed": True,
        "already_processed": False,
        "order_id": order_id,
        "dispatch_needs_attention": dispatch_error,
        "order": db.get_customer_order(order_id),
    }


@router.post("/api/payments/stripe/confirm")
async def api_confirm_stripe_payment(body: StripeConfirmIn):
    if not config.stripe_configured():
        raise HTTPException(status_code=503, detail="A Stripe test Secret Key must be configured.")
    try:
        session = _as_dict(
            stripe.checkout.Session.retrieve(
                body.session_id,
                api_key=config.STRIPE_SECRET_KEY,
            )
        )
    except stripe.InvalidRequestError as exc:
        raise HTTPException(status_code=404, detail="Stripe Checkout session was not found.") from exc
    except stripe.StripeError as exc:
        logger.exception("Could not verify Stripe Checkout session")
        raise _stripe_error(exc)
    if session.get("id") != body.session_id:
        raise HTTPException(status_code=400, detail="Stripe returned a different Checkout session.")
    return await _confirm_paid_session(session)
