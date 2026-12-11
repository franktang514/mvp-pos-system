"""
brew_v1 orchestration — deterministic state machine (AIC-ORCH-001 v1.1).

POS remains System of Record. This module plans task cards + job intents
and advances runs when Middleware reports normalised status.
AI ranking is optional and must not block Zero-AI MVP.
"""

from __future__ import annotations

import logging
from typing import Any

from app import config
from app import domain as D
from app import domain_schema as ds
from app import database as db
from app.integration.enqueue import enqueue_order_confirmed
from app.integration.dispatcher import dispatch_next, apply_job_status_event
from app.integration.errors import IntegrationError
from app.integration.schemas import JobStatusEvent, OrderConfirmedEvent, OrderItemIntent, JobParams
from app.orchestration.strategies import get_prioritizer

logger = logging.getLogger("ai_coffee.orchestration")


def _transition(run: dict[str, Any], node: str, status: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    ctx = context if context is not None else run.get("context") or {}
    return ds.update_workflow_run(
        run["id"], current_node=node, status=status, context=ctx
    )


def start_brew_for_order(order_id: int, priority: int = 100) -> dict[str, Any]:
    """
    Entry: order paid/confirmed.
    Validate → expand → plan cards + (maybe) enqueue → wait.
    """
    order = db.get_customer_order(order_id)
    if order["status"] in (D.LEGACY_PENDING_PAYMENT, D.ORDER_RECEIVED, "pending_payment"):
        raise ValueError(f"訂單狀態「{order['status']}」無法開始出品編排")

    idem_key = order.get("idempotency_key") or f"order:{order_id}:confirm"
    existing = ds.idempotency_get(f"orch:{idem_key}")
    if existing and existing.get("run_ids"):
        return {"ok": True, "idempotent_hit": True, **existing}

    run = ds.create_workflow_run(
        order_id=order_id,
        workflow_key=config.ORCH_WORKFLOW_KEY,
        current_node=D.NODE_VALIDATE,
        context={"priority": priority, "idempotency_key": idem_key},
    )

    items = order.get("items") or []
    if not items:
        _transition(run, D.NODE_END, D.RUN_FAILED, {**run["context"], "error": "no_items"})
        raise ValueError("訂單無品項")

    run = _transition(run, D.NODE_EXPAND, D.RUN_RUNNING)

    units: list[dict[str, Any]] = []
    for it in items:
        name = it["product_name"]
        recipe_id = it.get("recipe_id") or D.recipe_for_product(name)
        qty = int(it["quantity"] or 1)
        units.append(
            {
                "order_item_id": it["id"],
                "name": name,
                "qty": qty,
                "recipe_id": recipe_id,
                "unit_price": float(it["unit_price"]),
                "priority": priority,
                "created_at": order.get("created_at") or "",
                "sku_code": str(it.get("product_id") or ""),
            }
        )
        try:
            with db.get_conn() as conn:
                conn.execute(
                    "UPDATE customer_order_items SET recipe_id=?, line_status=? WHERE id=?",
                    (recipe_id, D.LINE_PENDING, it["id"]),
                )
                conn.commit()
        except Exception:
            pass

    units = get_prioritizer().prioritize(units)
    run = _transition(run, D.NODE_PLAN, D.RUN_RUNNING, {**run["context"], "units": len(units)})

    machine_units = [u for u in units if D.is_machine_recipe(u["recipe_id"])]
    manual_units = [u for u in units if not D.is_machine_recipe(u["recipe_id"])]

    for u in machine_units:
        ds.create_task_card(
            order_id=order_id,
            order_item_id=u["order_item_id"],
            job_id=None,
            card_type=D.CARD_BREW,
            title=f"等待出品 — {u['name']}",
            steps=[
                "查看燈號／任務",
                f"確認品項 {u['name']}",
                "準備杯套",
                "機器完成後取杯",
            ],
            priority_color=D.COLOR_YELLOW,
        )
    for u in manual_units:
        ds.create_task_card(
            order_id=order_id,
            order_item_id=u["order_item_id"],
            job_id=None,
            card_type=D.CARD_BREW,
            title=f"人手出品 — {u['name']} x{u['qty']}",
            steps=[
                f"依 SOP 製作 {u['name']}",
                "完成後按「做完了」",
                "交給顧客",
            ],
            priority_color=D.COLOR_YELLOW,
        )

    job_ids: list[str] = []
    queue_position = 0
    estimated = 0
    branch = "machine"

    if machine_units:
        run = _transition(run, D.NODE_ENQUEUE, D.RUN_RUNNING)
        intents = [
            OrderItemIntent(
                order_item_id=u["order_item_id"],
                sku_code=u["sku_code"],
                name=u["name"],
                qty=u["qty"],
                recipe_id=u["recipe_id"],
                params=JobParams(),
                unit_price=u["unit_price"],
            )
            for u in machine_units
        ]
        event = OrderConfirmedEvent(
            order_id=order_id,
            store_id=order.get("store_id") or D.DEFAULT_STORE_ID,
            channel=order.get("channel") or D.CHANNEL_QR_WEB,
            status=D.ORDER_PAID,
            priority=priority,
            idempotency_key=idem_key,
            items=intents,
        )
        try:
            enq = enqueue_order_confirmed(event)
        except IntegrationError:
            raise
        job_ids = enq.job_ids
        queue_position = enq.queue_position
        estimated = enq.estimated_wait_seconds
        run = _transition(
            run,
            D.NODE_AWAIT_PROD,
            D.RUN_WAITING,
            {
                "priority": priority,
                "idempotency_key": idem_key,
                "job_ids": job_ids,
                "queue_position": queue_position,
                "branch": "machine",
                "has_manual": bool(manual_units),
            },
        )
    else:
        branch = "manual"
        run = _transition(
            run,
            D.NODE_MANUAL_BREW,
            D.RUN_WAITING,
            {
                "priority": priority,
                "idempotency_key": idem_key,
                "job_ids": [],
                "branch": "manual",
            },
        )

    try:
        db.update_customer_order_status(order_id, D.LEGACY_PREPARING)
    except Exception:
        pass

    result = {
        "ok": True,
        "run_id": run["id"],
        "run_ids": [run["id"]],
        "job_ids": job_ids,
        "queue_position": queue_position,
        "estimated_wait_seconds": estimated,
        "workflow_key": run["workflow_key"],
        "current_node": run["current_node"],
        "branch": branch,
    }
    ds.idempotency_put(f"orch:{idem_key}", result)
    ds.append_event(D.EVT_ORDER_CONFIRMED, "order", str(order_id), result)
    return result


async def kick_dispatcher() -> dict[str, Any] | None:
    return await dispatch_next()


def on_job_status(event: JobStatusEvent) -> dict[str, Any]:
    """Wake AwaitProduction and advance when jobs complete / error."""
    job = apply_job_status_event(event)

    runs = ds.list_workflow_runs(order_id=job.get("order_id"), limit=10)
    for run in runs:
        if run["status"] not in (D.RUN_WAITING, D.RUN_RUNNING):
            continue
        ctx = run["context"]
        job_ids = ctx.get("job_ids") or []
        if job["id"] not in job_ids:
            continue
        if run.get("current_node") != D.NODE_AWAIT_PROD:
            continue
        if event.status == D.JOB_COMPLETED:
            all_done = True
            for jid in job_ids:
                try:
                    j = ds.get_machine_job(jid)
                    if j["status"] != D.JOB_COMPLETED:
                        all_done = False
                        break
                except ValueError:
                    all_done = False
                    break
            if all_done:
                ds.create_task_card(
                    order_id=job.get("order_id"),
                    order_item_id=job.get("order_item_id"),
                    job_id=job["id"],
                    card_type=D.CARD_HANDOFF,
                    title="取杯交付",
                    steps=["確認杯型", "放杯套", "交給顧客", "在系統按完成"],
                    priority_color=D.COLOR_GREEN,
                    assignee_role="staff",
                )
                if config.ORCH_REQUIRE_PICKUP_CONFIRM:
                    _transition(run, D.NODE_AWAIT_PICKUP, D.RUN_WAITING, ctx)
                    try:
                        db.update_customer_order_status(job["order_id"], D.ORDER_READY)
                    except Exception:
                        try:
                            db.update_customer_order_status(job["order_id"], "ready")
                        except Exception:
                            pass
                else:
                    _transition(run, D.NODE_END, D.RUN_SUCCEEDED, ctx)
                    if config.MW_AUTO_CLOSE_ORDER_ON_COMPLETED:
                        try:
                            db.update_customer_order_status(job["order_id"], D.ORDER_COMPLETED)
                        except Exception:
                            pass
        elif event.status == D.JOB_ERROR:
            action = (config.ORCH_ON_MACHINE_ERROR or "hold").lower()
            ctx = {**ctx, "error_job": job["id"], "error_code": event.error_code}
            if action == "cancel":
                _transition(run, D.NODE_END, D.RUN_FAILED, ctx)
            elif action == "manual":
                _transition(run, D.NODE_MANUAL_BREW, D.RUN_WAITING, ctx)
            else:
                _transition(run, D.NODE_STAFF_INTERVENE, D.RUN_WAITING, ctx)

    return {"job": job}


def confirm_pickup(order_id: int) -> dict[str, Any]:
    """N7 → N8. Staff / customer pickup confirmation. Does not talk to the machine."""
    advanced = []
    for run in ds.list_workflow_runs(order_id=order_id, limit=20):
        if run["status"] not in (D.RUN_WAITING, D.RUN_RUNNING):
            continue
        if run["current_node"] in (
            D.NODE_AWAIT_PICKUP,
            D.NODE_STAFF_HANDOFF,
            D.NODE_MANUAL_BREW,
        ):
            updated = _transition(run, D.NODE_COMPLETE, D.RUN_RUNNING, run["context"])
            updated = _transition(updated, D.NODE_END, D.RUN_SUCCEEDED, run["context"])
            advanced.append(updated["id"])
    try:
        db.update_customer_order_status(order_id, D.ORDER_COMPLETED)
    except Exception:
        try:
            db.update_customer_order_status(order_id, "completed")
        except Exception:
            pass
    ds.append_event(D.EVT_TASK_COMPLETED, "order", str(order_id), {"pickup": True, "runs": advanced})
    return {"ok": True, "order_id": order_id, "runs": advanced}


async def confirm_and_dispatch(order_id: int) -> dict[str, Any]:
    """Full pipeline after payment: orchestrate + start machine mock."""
    plan = start_brew_for_order(order_id)
    started = []
    for _ in range(len(plan.get("job_ids") or []) + 1):
        r = await dispatch_next()
        if not r:
            break
        if r.get("started"):
            started.append(r["job_id"])
        if r.get("skipped") and r.get("reason") == "machine_busy":
            continue
        if r.get("error"):
            break
    plan["dispatched"] = started
    return plan
