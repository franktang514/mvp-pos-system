"""Middleware jobs + task cards + workflow + queue (ARCH / MW / ORCH)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse

from app import domain as D
from app import domain_schema as ds
from app import config
from app.orchestration.engine import on_job_status, confirm_pickup
from app.integration.schemas import JobStatusEvent, OrderConfirmedEvent
from app.integration.enqueue import enqueue_order_confirmed
from app.integration.dispatcher import dispatch_next, apply_job_status_event, cancel_job
from app.integration.errors import IntegrationError

router = APIRouter(tags=["middleware"])


def _http_err(exc: IntegrationError) -> HTTPException:
    return HTTPException(
        status_code=exc.http_status,
        detail={"error_code": exc.code, "message": str(exc)},
    )


@router.post("/internal/v1/jobs/from-order")
def api_mw_enqueue(body: OrderConfirmedEvent):
    try:
        result = enqueue_order_confirmed(body)
    except IntegrationError as e:
        raise _http_err(e) from e
    return JSONResponse(status_code=202, content=result.model_dump())


@router.post("/internal/v1/jobs/dispatch")
async def api_mw_dispatch():
    return {"ok": True, "result": await dispatch_next()}


@router.post("/internal/v1/jobs/status")
def api_mw_job_status(body: JobStatusEvent):
    return {"ok": True, **on_job_status(body)}


@router.post("/internal/v1/machine/events")
def api_mw_machine_events(
    body: JobStatusEvent,
    x_signature: Optional[str] = Header(default=None, alias="X-Signature"),
):
    """Machine webhook (HMAC optional in MVP). Always normalised then wakes ORCH."""
    if config.MW_WEBHOOK_SECRET:
        if not x_signature or x_signature != config.MW_WEBHOOK_SECRET:
            raise HTTPException(status_code=401, detail={"error_code": "MW_SCHEMA_INVALID", "message": "invalid webhook signature"})
    job = apply_job_status_event(body, wake=True)
    return {"ok": True, "job": job}


@router.post("/internal/v1/jobs/{job_id}/cancel")
async def api_mw_cancel_job(job_id: str):
    try:
        job = await cancel_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"ok": True, "job": job}


@router.get("/api/jobs")
def api_list_jobs(status: Optional[str] = None, limit: int = 50):
    return {"jobs": ds.list_jobs(status=status, limit=limit)}


@router.get("/api/jobs/{job_id}")
def api_get_job(job_id: str):
    try:
        return ds.get_machine_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/api/task-cards")
def api_list_task_cards(limit: int = 50):
    return {"task_cards": ds.list_open_task_cards(limit=limit)}


@router.post("/api/task-cards/{task_id}/complete")
def api_complete_task_card(task_id: str):
    try:
        return {"ok": True, "task_card": ds.complete_task_card(task_id)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/api/workflow/runs")
def api_list_workflow_runs(order_id: Optional[int] = None, limit: int = 30):
    return {"runs": ds.list_workflow_runs(order_id=order_id, limit=limit)}


@router.get("/api/workflow/runs/{run_id}")
def api_get_workflow_run(run_id: str):
    try:
        return ds.get_workflow_run(run_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/api/orders/{order_id}/pickup")
def api_pickup(order_id: int):
    """Staff/customer pickup confirm (ORCH N7). Does not call the machine."""
    return confirm_pickup(order_id)


@router.get("/api/event-log")
def api_event_log(limit: int = 50):
    return {"events": ds.list_event_log(limit=limit)}


@router.get("/api/queue/control")
def api_queue_control():
    return {"held": ds.queue_is_held(), "error_streak": ds.queue_error_streak()}


@router.post("/api/queue/hold")
def api_queue_hold(reason: str = "manual"):
    return {"ok": True, **ds.set_queue_hold(True, reason=reason)}


@router.post("/api/queue/resume")
async def api_queue_resume():
    ds.set_queue_hold(False, reason="")
    ds.reset_error_streak()
    result = await dispatch_next()
    return {"ok": True, "held": False, "dispatch": result}


@router.get("/api/domain/constants")
def api_domain_constants():
    return {
        "job_status": [
            D.JOB_QUEUED,
            D.JOB_STARTED,
            D.JOB_IN_PROGRESS,
            D.JOB_COMPLETED,
            D.JOB_ERROR,
            D.JOB_CANCELLED,
        ],
        "error_codes": [
            D.MW_SCHEMA_INVALID,
            D.MW_RECIPE_UNKNOWN,
            D.MW_MACHINE_BUSY,
            D.MW_MACHINE_FAULT,
            D.MW_QUEUE_FROZEN,
            D.MW_ILLEGAL_TRANSITION,
        ],
        "workflow_nodes": [
            D.NODE_VALIDATE,
            D.NODE_EXPAND,
            D.NODE_PLAN,
            D.NODE_ENQUEUE,
            D.NODE_AWAIT_PROD,
            D.NODE_STAFF_HANDOFF,
            D.NODE_AWAIT_PICKUP,
            D.NODE_MANUAL_BREW,
            D.NODE_STAFF_INTERVENE,
            D.NODE_COMPLETE,
            D.NODE_END,
        ],
        "zero_ai": not config.ORCH_ENABLE_AI_PRIORITIZER,
        "adapter": config.MW_MACHINE_ADAPTER,
    }
