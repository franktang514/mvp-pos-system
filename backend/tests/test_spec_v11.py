"""Alignment tests vs finalized AIC-MW-001 / AIC-ORCH-001 v1.1."""

from __future__ import annotations

from app import domain as D
from app.integration.enqueue import enqueue_order_confirmed
from app.integration.errors import IntegrationError
from app.integration.schemas import OrderConfirmedEvent, OrderItemIntent, JobStatusEvent
from app import domain_schema as ds
from app.orchestration.engine import start_brew_for_order, on_job_status, confirm_pickup


def _paid_order(client, qty=1):
    menu = client.get("/api/menu").json()["products"]
    pid = menu[0]["id"]
    created = client.post(
        "/api/customer/orders",
        json={
            "items": [{"product_id": pid, "quantity": qty}],
            "pay_now": False,
            "customer_name": "spec",
        },
    )
    order_id = created.json()["order"]["id"]
    paid = client.post(f"/api/customer/orders/{order_id}/pay")
    assert paid.status_code == 200, paid.text
    return paid.json()["order"]


def test_from_order_returns_202(client):
    order = _paid_order(client)
    item = order["items"][0]
    body = {
        "order_id": order["id"],
        "status": "paid",
        "idempotency_key": f"http-202-{order['id']}",
        "items": [
            {
                "order_item_id": item["id"],
                "name": item["product_name"],
                "qty": 1,
                "recipe_id": D.recipe_for_product(item["product_name"]),
            }
        ],
    }
    r = client.post("/internal/v1/jobs/from-order", json=body)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "ACCEPTED"


def test_enqueue_rejects_unpaid(client, temp_db):
    event = OrderConfirmedEvent(
        order_id=1,
        status="pending_payment",
        idempotency_key="unpaid-1",
        items=[
            OrderItemIntent(order_item_id=1, name="Latte", qty=1, recipe_id="RCP-LATTE-HOT")
        ],
    )
    try:
        enqueue_order_confirmed(event)
        assert False, "expected IntegrationError"
    except IntegrationError as e:
        assert e.http_status == 409
        assert e.code == D.MW_SCHEMA_INVALID


def test_enqueue_rejects_manual_recipe(client, temp_db):
    event = OrderConfirmedEvent(
        order_id=1,
        status="paid",
        idempotency_key="manual-recipe-1",
        items=[OrderItemIntent(order_item_id=1, name="Latte", qty=1, recipe_id="MANUAL")],
    )
    try:
        enqueue_order_confirmed(event)
        assert False, "expected IntegrationError"
    except IntegrationError as e:
        assert e.code == D.MW_RECIPE_UNKNOWN
        assert e.http_status == 400


def test_illegal_job_transition_ignored(client):
    order = _paid_order(client)
    jobs = client.get("/api/jobs", params={"limit": 20}).json()["jobs"]
    completed = [j for j in jobs if j["order_id"] == order["id"] and j["status"] == "completed"]
    assert completed, jobs
    jid = completed[0]["id"]
    # completed → in_progress must be ignored
    ds.update_job_status(jid, D.JOB_IN_PROGRESS)
    again = ds.get_machine_job(jid)
    assert again["status"] == D.JOB_COMPLETED


def test_manual_brew_skips_middleware(client):
    menu = client.get("/api/menu").json()["products"]
    pid = menu[0]["id"]
    created = client.post(
        "/api/customer/orders",
        json={"items": [{"product_id": pid, "quantity": 1}], "pay_now": True},
    )
    order = created.json()["order"]
    item_id = order["items"][0]["id"]
    from app.database import get_conn

    with get_conn() as conn:
        conn.execute(
            "UPDATE customer_order_items SET recipe_id=? WHERE id=?",
            ("MANUAL", item_id),
        )
        conn.commit()

    # force new orch key
    with get_conn() as conn:
        conn.execute(
            "UPDATE customer_orders SET idempotency_key=? WHERE id=?",
            (f"manual-{order['id']}", order["id"]),
        )
        conn.commit()

    plan = start_brew_for_order(order["id"])
    assert plan["branch"] == "manual"
    assert plan["job_ids"] == []
    assert plan["current_node"] == D.NODE_MANUAL_BREW
    cards = client.get("/api/task-cards").json()["task_cards"]
    assert any("人手出品" in c["title"] for c in cards)


def test_pickup_advances_run(client):
    order = _paid_order(client)
    oid = order["id"]
    runs = client.get("/api/workflow/runs", params={"order_id": oid}).json()["runs"]
    assert runs
    r = confirm_pickup(oid)
    assert r["ok"] is True
    runs2 = client.get("/api/workflow/runs", params={"order_id": oid}).json()["runs"]
    assert runs2[0]["status"] == D.RUN_SUCCEEDED
    assert runs2[0]["current_node"] == D.NODE_END


def test_unsigned_webhook_ok_without_secret(client):
    order = _paid_order(client)
    jobs = [j for j in client.get("/api/jobs").json()["jobs"] if j["order_id"] == order["id"]]
    jid = jobs[0]["id"]
    r = client.post(
        "/internal/v1/machine/events",
        json={"job_id": jid, "status": "completed"},
    )
    assert r.status_code == 200
