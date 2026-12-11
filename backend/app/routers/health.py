"""Health + domain constants."""
from __future__ import annotations
from fastapi import APIRouter
from app import config
from app import domain as D
from app.db.connection import check_db_health

router = APIRouter(tags=["system"])

@router.get("/api/health")
def health():
    db_health = check_db_health()
    overall = "ok" if db_health.get("ok") else "degraded"
    return {
        "status": overall,
        "app": "AI Coffee POS API",
        "role": "backend",
        "version": "1.2.0",
        "store_id": config.STORE_ID,
        "mw_mode": config.MW_MODE,
        "mw_adapter": config.MW_MACHINE_ADAPTER,
        "orch_workflow": config.ORCH_WORKFLOW_KEY,
        "orch_ai_prioritizer": config.ORCH_ENABLE_AI_PRIORITIZER,
        "deepseek": config.deepseek_configured(),
        "db": db_health,
    }

@router.get("/api/domain/constants")
def api_domain_constants():
    return {
        "order_status": [D.ORDER_RECEIVED, D.ORDER_PAID, D.ORDER_QUEUED, D.ORDER_BREWING, D.ORDER_READY, D.ORDER_COMPLETED, D.ORDER_CANCELLED, D.ORDER_ERROR],
        "legacy_order_status": [D.LEGACY_PENDING_PAYMENT, D.ORDER_PAID, D.LEGACY_PREPARING, D.ORDER_READY, D.ORDER_COMPLETED, D.ORDER_CANCELLED],
        "job_status": [D.JOB_QUEUED, D.JOB_STARTED, D.JOB_IN_PROGRESS, D.JOB_COMPLETED, D.JOB_ERROR, D.JOB_CANCELLED],
        "line_status": [D.LINE_PENDING, D.LINE_BREWING, D.LINE_DONE, D.LINE_ERROR, D.LINE_CANCELLED],
        "card_types": [D.CARD_BREW, D.CARD_RESTOCK, D.CARD_ALERT, D.CARD_SUPPORT],
        "workflow_key": config.ORCH_WORKFLOW_KEY,
        "store_id": config.STORE_ID,
        "product_recipe_map": D.PRODUCT_RECIPE_MAP,
    }

