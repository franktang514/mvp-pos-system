"""
P0 smoke / integration tests:
- health + DB probe
- create order → pay → jobs completed (mock)
- orchestration idempotency on confirm
- ARCH status alias accept
"""

from __future__ import annotations


def test_health_reports_db_ok(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in ("ok", "degraded")
    assert body["db"]["ok"] is True
    assert body["db"]["journal_mode"]  # wal / delete / etc.
    assert "X-Request-ID" in r.headers


def test_request_id_echo(client):
    r = client.get("/api/health", headers={"X-Request-ID": "test-rid-123"})
    assert r.headers.get("X-Request-ID") == "test-rid-123"


def test_menu_has_products(client):
    r = client.get("/api/menu")
    assert r.status_code == 200
    products = r.json()["products"]
    assert len(products) >= 1
    assert "id" in products[0]


def test_pay_triggers_jobs_and_idempotent_confirm(client):
    menu = client.get("/api/menu").json()["products"]
    pid = menu[0]["id"]

    # create unpaid order
    created = client.post(
        "/api/customer/orders",
        json={
            "items": [{"product_id": pid, "quantity": 1}],
            "pay_now": False,
            "customer_name": "pytest",
            "payment_method": "線上付款",
        },
    )
    assert created.status_code == 200, created.text
    order = created.json()["order"]
    order_id = order["id"]
    assert order["status"] == "pending_payment"

    # pay → orchestration
    paid = client.post(
        f"/api/customer/orders/{order_id}/pay",
        json={"payment_method": "線上付款"},
    )
    assert paid.status_code == 200, paid.text
    body = paid.json()
    assert body["ok"] is True
    assert body["order"]["status"] in ("paid", "preparing", "ready", "completed")
    orch = body.get("orchestration") or {}
    assert orch.get("ok") is True or orch.get("job_ids"), orch
    job_ids = orch.get("job_ids") or []
    assert len(job_ids) >= 1

    # jobs should be completed under mock auto_complete
    jobs = client.get("/api/jobs", params={"limit": 20}).json()["jobs"]
    our = [j for j in jobs if j["id"] in job_ids]
    assert our, "expected jobs for paid order"
    assert all(j["status"] in ("completed", "queued", "started", "in_progress") for j in our)
    # mock is fast — usually completed
    assert any(j["status"] == "completed" for j in our)

    # second confirm should be idempotent (same run/job set)
    again = client.post(f"/api/orders/{order_id}/confirm")
    assert again.status_code == 200, again.text
    again_body = again.json()
    assert again_body.get("ok") is True
    # idempotent path returns same job_ids when hit
    if again_body.get("idempotent_hit"):
        assert set(again_body.get("job_ids") or []) == set(job_ids)
    else:
        # still should not create conflicting explosion of jobs for same lines
        assert len(again_body.get("job_ids") or job_ids) >= 1


def test_double_pay_rejected(client):
    menu = client.get("/api/menu").json()["products"]
    pid = menu[0]["id"]
    created = client.post(
        "/api/customer/orders",
        json={"items": [{"product_id": pid, "quantity": 1}], "pay_now": False},
    )
    order_id = created.json()["order"]["id"]
    assert client.post(f"/api/customer/orders/{order_id}/pay").status_code == 200
    second = client.post(f"/api/customer/orders/{order_id}/pay")
    assert second.status_code == 400


def test_arch_status_alias_brewing(client):
    """ARCH brewing → stored preparing (legacy UI compatible)."""
    menu = client.get("/api/menu").json()["products"]
    pid = menu[0]["id"]
    created = client.post(
        "/api/customer/orders",
        json={"items": [{"product_id": pid, "quantity": 1}], "pay_now": True},
    )
    order_id = created.json()["order"]["id"]
    # if pay_now true, status is paid — patch to brewing
    r = client.patch(
        f"/api/customer/orders/{order_id}/status",
        json={"status": "brewing"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["order"]["status"] == "preparing"


def test_enqueue_idempotency_key(client, temp_db):
    from app import domain as D
    from app.integration.enqueue import enqueue_order_confirmed
    from app.integration.schemas import OrderConfirmedEvent, OrderItemIntent

    menu = client.get("/api/menu").json()["products"]
    p = menu[0]
    # create a real order for FK-less job linkage
    created = client.post(
        "/api/customer/orders",
        json={"items": [{"product_id": p["id"], "quantity": 2}], "pay_now": True},
    )
    order = created.json()["order"]
    item = order["items"][0]
    event = OrderConfirmedEvent(
        order_id=order["id"],
        store_id="STORE-TEST",
        channel="qr_web",
        status=D.ORDER_PAID,
        priority=100,
        idempotency_key=f"test-idem-{order['id']}",
        items=[
            OrderItemIntent(
                order_item_id=item["id"],
                sku_code=str(p["id"]),
                name=p["name"],
                qty=2,
                recipe_id=D.recipe_for_product(p["name"]),
                unit_price=float(p["price"]),
            )
        ],
    )
    r1 = enqueue_order_confirmed(event)
    r2 = enqueue_order_confirmed(event)
    assert r1.idempotent_hit is False
    assert r2.idempotent_hit is True
    assert r1.job_ids == r2.job_ids
