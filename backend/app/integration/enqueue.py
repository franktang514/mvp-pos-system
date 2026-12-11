"""OrderConfirmed → machine_jobs (idempotent)."""

from __future__ import annotations

from urllib.parse import urlparse

from app import config
from app import domain as D
from app import domain_schema as ds
from app.integration.errors import IntegrationError
from app.integration.schemas import EnqueueResult, OrderConfirmedEvent


def _assert_callback_host(url: str | None) -> None:
    if not url:
        return
    host = (urlparse(url).hostname or "").lower()
    allow = {
        h.strip().lower()
        for h in (config.MW_CALLBACK_HOST_ALLOWLIST or "").split(",")
        if h.strip()
    }
    if host not in allow:
        raise IntegrationError(
            D.MW_SCHEMA_INVALID,
            f"callback_url host 不在 allowlist: {host}",
            http_status=400,
        )


def enqueue_order_confirmed(event: OrderConfirmedEvent) -> EnqueueResult:
    """
    Map POS order items to machine_jobs.
    Idempotent via event.idempotency_key.
    """
    if event.status not in (D.ORDER_PAID, "paid", "confirmed"):
        raise IntegrationError(
            D.MW_SCHEMA_INVALID,
            f"訂單狀態「{event.status}」不可出杯",
            http_status=409,
        )
    if not event.items:
        raise IntegrationError(D.MW_SCHEMA_INVALID, "items 不可為空", http_status=400)
    _assert_callback_host(event.callback_url)

    existing = ds.idempotency_get(event.idempotency_key)
    if existing and "job_ids" in existing:
        return EnqueueResult(
            status="ACCEPTED",
            order_id=event.order_id,
            job_ids=existing["job_ids"],
            queue_position=existing.get("queue_position", 0),
            estimated_wait_seconds=existing.get("estimated_wait_seconds", 90),
            idempotent_hit=True,
        )

    job_ids: list[str] = []
    for item in event.items:
        if not D.is_machine_recipe(item.recipe_id):
            raise IntegrationError(
                D.MW_RECIPE_UNKNOWN,
                f"recipe_id 不可入列機器: {item.recipe_id!r}",
                http_status=400,
            )
        # expand qty into separate jobs when ORCH_SPLIT_QTY
        times = item.qty if config.ORCH_SPLIT_QTY else 1
        for n in range(times):
            key = f"{event.idempotency_key}:{item.order_item_id}:{n}"
            payload = item.params.model_dump()
            if not config.ORCH_SPLIT_QTY and item.qty > 1:
                payload["qty"] = item.qty
            job = ds.create_machine_job(
                order_id=event.order_id,
                order_item_id=item.order_item_id,
                recipe_id=item.recipe_id,
                payload=payload,
                priority=event.priority,
                idempotency_key=key,
            )
            job_ids.append(job["id"])

    queued = ds.list_jobs(status=D.JOB_QUEUED, limit=500)
    position = max(1, len(queued))
    wait = position * 30  # rough 30s per job estimate

    result = {
        "job_ids": job_ids,
        "queue_position": position,
        "estimated_wait_seconds": wait,
    }
    ds.idempotency_put(event.idempotency_key, result)
    ds.append_event(
        D.EVT_JOB_ENQUEUED,
        "order",
        str(event.order_id),
        {"job_ids": job_ids, "idempotency_key": event.idempotency_key},
    )
    return EnqueueResult(
        status="ACCEPTED",
        order_id=event.order_id,
        job_ids=job_ids,
        queue_position=position,
        estimated_wait_seconds=wait,
        idempotent_hit=False,
    )
