"""Rule dispatcher + status application (Middleware) — AIC-MW-001."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from app import config
from app import domain as D
from app import domain_schema as ds
from app.integration.adapters.mock import MockMachineAdapter
from app.integration.adapters.vendor_rest import VendorRestAdapter
from app.integration.schemas import JobStatusEvent, StartJobCommand

logger = logging.getLogger("ai_coffee.integration.dispatcher")


class _MachineAdapter(Protocol):
    async def start_job(self, cmd: StartJobCommand) -> None: ...
    async def cancel_job(self, job_id: str) -> None: ...


_adapter: _MachineAdapter | None = None


def reset_adapter() -> None:
    """Test helper — force adapter re-create."""
    global _adapter
    _adapter = None


def get_adapter() -> _MachineAdapter:
    global _adapter
    if _adapter is None:
        mode = (config.MW_MACHINE_ADAPTER or "mock").lower()
        if mode == "vendor_rest":
            logger.info("Using VendorRestAdapter base=%s", config.MW_VENDOR_BASE_URL)
            _adapter = VendorRestAdapter()
        else:
            if mode not in ("mock", "edge"):
                logger.warning("Unknown MW_MACHINE_ADAPTER=%s; using mock", mode)
            _adapter = MockMachineAdapter(
                delay_sec=config.MW_MOCK_DELAY_SEC,
                auto_complete=True,
            )
    return _adapter


def _wake_orchestration(event: JobStatusEvent) -> None:
    """Status events wake AwaitProduction (ORCH). Avoided at import time to prevent cycles."""
    from app.orchestration.engine import on_job_status

    on_job_status(event)


async def dispatch_next() -> dict[str, Any] | None:
    """Pick next queued job (FIFO + priority) and start via adapter."""
    if ds.queue_is_held():
        return {"skipped": True, "reason": "queue_held", "error_code": D.MW_QUEUE_FROZEN}

    inflight = ds.count_inflight_jobs()
    max_in = 99 if config.MW_ALLOW_PARALLEL else max(1, config.MW_MAX_INFLIGHT)
    if inflight >= max_in:
        return {"skipped": True, "reason": "machine_busy", "error_code": D.MW_MACHINE_BUSY}

    job = ds.claim_next_queued_job()
    if not job:
        return None

    cmd = StartJobCommand(
        job_id=job["id"],
        recipe_id=job["recipe_id"],
        params=job.get("payload") or {},
        idempotency_key=job["idempotency_key"],
    )
    adapter = get_adapter()
    try:
        await adapter.start_job(cmd)
    except Exception as e:
        logger.exception("start_job failed")
        ds.update_job_status(job["id"], D.JOB_ERROR, error_code=D.MW_MACHINE_FAULT)
        _on_machine_error(job, D.MW_MACHINE_FAULT)
        return {"error": True, "job_id": job["id"], "detail": str(e), "error_code": D.MW_MACHINE_FAULT}

    ds.reset_error_streak()
    latest = ds.get_machine_job(job["id"])
    # Mock (and some adapters) finish inline — wake ORCH with normalised event.
    if latest["status"] in D.JOB_TERMINAL:
        _wake_orchestration(
            JobStatusEvent(
                job_id=latest["id"],
                status=latest["status"],
                error_code=latest.get("error_code"),
            )
        )
    return {"started": True, "job_id": job["id"], "status": latest["status"]}


def apply_job_status_event(event: JobStatusEvent, *, wake: bool = False) -> dict[str, Any]:
    """Normalize & apply status; used by webhook / poll. Does not invent orders."""
    allowed = {
        D.JOB_QUEUED,
        D.JOB_STARTED,
        D.JOB_IN_PROGRESS,
        D.JOB_COMPLETED,
        D.JOB_ERROR,
        D.JOB_CANCELLED,
    }
    status = event.status
    if status not in allowed:
        raw = (event.raw_vendor_code or status or "").upper()
        if raw in ("OK", "DONE", "COMPLETE", "COMPLETED"):
            status = D.JOB_COMPLETED
        elif raw in ("ERR", "ERROR", "FAIL", "FAILED"):
            status = D.JOB_ERROR
        elif raw in ("BUSY", "RUN", "RUNNING"):
            status = D.JOB_IN_PROGRESS
        else:
            status = D.JOB_ERROR
            event.error_code = event.error_code or f"{D.MW_MACHINE_FAULT}:unknown:{raw}"

    before = None
    try:
        before = ds.get_machine_job(event.job_id)
    except ValueError:
        raise

    job = ds.update_job_status(
        event.job_id,
        status,
        error_code=event.error_code,
        vendor_code=event.raw_vendor_code,
    )

    applied = before["status"] != job["status"]
    if applied and status == D.JOB_ERROR:
        _on_machine_error(job, event.error_code or D.MW_MACHINE_FAULT)
    if applied and status == D.JOB_COMPLETED:
        ds.reset_error_streak()

    if wake:
        _wake_orchestration(
            JobStatusEvent(
                job_id=job["id"],
                status=job["status"],
                error_code=job.get("error_code"),
                raw_vendor_code=event.raw_vendor_code,
            )
        )
    return job


def _on_machine_error(job: dict[str, Any], error_code: str) -> None:
    streak = ds.bump_error_streak()
    if streak >= config.MW_FREEZE_AFTER_ERRORS or config.ORCH_ON_MACHINE_ERROR == "hold":
        ds.set_queue_hold(True, reason=f"job_error:{job.get('id')}:{error_code}")
    ds.create_task_card(
        order_id=job.get("order_id"),
        order_item_id=job.get("order_item_id"),
        job_id=job.get("id"),
        card_type=D.CARD_ALERT,
        title="出品失敗 — 請店長處理",
        steps=["查看錯誤代碼", "重試、改人手，或退款", "確認後解除佇列凍結"],
        priority_color=D.COLOR_RED,
        assignee_role="manager",
    )


async def cancel_job(job_id: str) -> dict[str, Any]:
    adapter = get_adapter()
    await adapter.cancel_job(job_id)
    job = ds.get_machine_job(job_id)
    if job["status"] not in D.JOB_TERMINAL:
        job = ds.update_job_status(job_id, D.JOB_CANCELLED, error_code=D.MW_CANCELLED_BY_STAFF)
    return job
