"""Stripe success-URL confirmation and checkout tests."""
from __future__ import annotations

from app import ai_agent
from app import config
from app import database as db
from app import domain_schema as ds
from app.routers import payments


def _create_stripe_order(client):
    product = client.get("/api/menu").json()["products"][0]
    response = client.post(
        "/api/customer/orders",
        json={
            "items": [{"product_id": product["id"], "quantity": 1}],
            "payment_method": "Stripe",
            "pay_now": True,
        },
    )
    assert response.status_code == 200, response.text
    order = response.json()["order"]
    assert order["status"] == "pending_payment"
    return order


def _configure_stripe(monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_unit_test")
    monkeypatch.setattr(config, "STRIPE_CURRENCY", "hkd")
    monkeypatch.setattr(config, "ORCH_AUTO_DISPATCH_ON_PAY", False)


def _paid_session(order, session_id="cs_test_checkout_paid", amount=None):
    expected_amount = round(float(order["total"]) * 100)
    return {
        "id": session_id,
        "mode": "payment",
        "livemode": False,
        "payment_status": "paid",
        "amount_total": expected_amount if amount is None else amount,
        "currency": "hkd",
        "client_reference_id": str(order["id"]),
        "metadata": {
            "order_id": str(order["id"]),
            "expected_amount": str(expected_amount),
            "currency": "hkd",
        },
    }


def test_stripe_checkout_requires_test_secret_key(client, monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "")
    order = _create_stripe_order(client)

    response = client.post(f"/api/customer/orders/{order['id']}/stripe-checkout")

    assert response.status_code == 503
    assert client.get(f"/api/customer/orders/{order['id']}").json()["status"] == "pending_payment"


def test_stripe_checkout_error_exposes_safe_diagnostics(client, monkeypatch):
    _configure_stripe(monkeypatch)
    order = _create_stripe_order(client)

    def fail_create(**kwargs):
        raise payments.stripe.AuthenticationError(
            "secret-bearing raw Stripe response",
            http_status=401,
        )

    monkeypatch.setattr(payments.stripe.checkout.Session, "create", fail_create)
    response = client.post(f"/api/customer/orders/{order['id']}/stripe-checkout")

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "AuthenticationError" in detail
    assert "Stripe HTTP 401" in detail
    assert "secret-bearing raw Stripe response" not in detail


def test_stripe_checkout_creates_and_reuses_open_session(client, monkeypatch):
    _configure_stripe(monkeypatch)
    order = _create_stripe_order(client)
    status = client.get("/api/payments/stripe/status").json()
    assert status["configured"] is True
    assert status["confirmation_mode"] == "success_url"
    created_sessions = []

    def create_session(**kwargs):
        created_sessions.append(kwargs)
        return {
            "id": "cs_test_checkout_1",
            "url": "https://checkout.stripe.test/session",
        }

    monkeypatch.setattr(payments.stripe.checkout.Session, "create", create_session)
    first = client.post(f"/api/customer/orders/{order['id']}/stripe-checkout")

    def retrieve_session(session_id, **kwargs):
        assert session_id == "cs_test_checkout_1"
        return {
            "id": session_id,
            "status": "open",
            "url": "https://checkout.stripe.test/session",
        }

    monkeypatch.setattr(payments.stripe.checkout.Session, "retrieve", retrieve_session)
    second = client.post(f"/api/customer/orders/{order['id']}/stripe-checkout")

    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["checkout_url"] == second.json()["checkout_url"]
    assert second.json()["reused"] is True
    assert len(created_sessions) == 1
    assert created_sessions[0]["mode"] == "payment"
    assert created_sessions[0]["allowed_payment_method_types"] == ["card"]
    assert created_sessions[0]["idempotency_key"] == f"cafe-order-{order['id']}-v2"
    assert created_sessions[0]["metadata"]["order_id"] == str(order["id"])
    assert "{CHECKOUT_SESSION_ID}" in created_sessions[0]["success_url"]
    assert client.get(f"/api/customer/orders/{order['id']}").json()["status"] == "pending_payment"


def test_success_url_session_confirmation_updates_order_once(client, monkeypatch):
    _configure_stripe(monkeypatch)
    order = _create_stripe_order(client)
    session_id = "cs_test_checkout_paid"
    ds.idempotency_put(
        f"stripe_checkout_order_{order['id']}",
        {"session_id": session_id, "amount": round(float(order["total"]) * 100)},
    )
    session = _paid_session(order, session_id)
    monkeypatch.setattr(
        payments.stripe.checkout.Session,
        "retrieve",
        lambda requested_id, **kwargs: session,
    )

    assert client.post(
        f"/api/customer/orders/{order['id']}/pay",
        json={"payment_method": "Stripe"},
    ).status_code == 409
    assert client.post(f"/api/orders/{order['id']}/confirm").status_code == 409
    assert client.patch(
        f"/api/customer/orders/{order['id']}/status",
        json={"status": "paid"},
    ).status_code == 409

    response = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": session_id},
    )
    assert response.status_code == 200, response.text
    paid_order = client.get(f"/api/customer/orders/{order['id']}").json()
    assert paid_order["status"] == "paid"
    assert paid_order["payment_method"] == "Stripe"
    assert paid_order["receipt_id"] is not None

    duplicate = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": session_id},
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["already_processed"] is True
    with db.get_conn() as conn:
        receipt_count = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
    assert receipt_count == 1


def test_stripe_confirmation_rejects_unregistered_or_unpaid_sessions(client, monkeypatch):
    _configure_stripe(monkeypatch)
    order = _create_stripe_order(client)
    expected_session_id = "cs_test_expected"
    ds.idempotency_put(
        f"stripe_checkout_order_{order['id']}",
        {"session_id": expected_session_id, "amount": round(float(order["total"]) * 100)},
    )

    monkeypatch.setattr(
        payments.stripe.checkout.Session,
        "retrieve",
        lambda session_id, **kwargs: _paid_session(order, "cs_test_unregistered"),
    )
    unregistered = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": "cs_test_unregistered"},
    )
    assert unregistered.status_code == 400

    monkeypatch.setattr(
        payments.stripe.checkout.Session,
        "retrieve",
        lambda session_id, **kwargs: _paid_session(order, expected_session_id, amount=1),
    )
    wrong_amount = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": expected_session_id},
    )
    assert wrong_amount.status_code == 400

    live_mode = _paid_session(order, expected_session_id)
    live_mode["livemode"] = True
    monkeypatch.setattr(
        payments.stripe.checkout.Session,
        "retrieve",
        lambda session_id, **kwargs: live_mode,
    )
    live_session = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": expected_session_id},
    )
    assert live_session.status_code == 400

    wrong_currency = _paid_session(order, expected_session_id)
    wrong_currency["currency"] = "usd"
    monkeypatch.setattr(
        payments.stripe.checkout.Session,
        "retrieve",
        lambda session_id, **kwargs: wrong_currency,
    )
    currency_mismatch = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": expected_session_id},
    )
    assert currency_mismatch.status_code == 400

    unpaid = _paid_session(order, expected_session_id)
    unpaid["payment_status"] = "unpaid"
    monkeypatch.setattr(
        payments.stripe.checkout.Session,
        "retrieve",
        lambda session_id, **kwargs: unpaid,
    )
    not_paid = client.post(
        "/api/payments/stripe/confirm",
        json={"session_id": expected_session_id},
    )

    assert not_paid.status_code == 409
    assert client.get(f"/api/customer/orders/{order['id']}").json()["status"] == "pending_payment"


def test_offline_order_chat_does_not_submit_unsupported_payment():
    result = ai_agent._fallback_order_chat(
        "兩杯美式，用八達通，確認下單",
        [{"id": 1, "name": "Americano", "price": 28}],
        [],
    )

    assert not any(action["type"] == "place_order" for action in result["actions"])
    assert "只支援 Stripe" in result["reply"]
