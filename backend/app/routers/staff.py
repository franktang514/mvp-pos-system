"""Staff traffic-light queue + cognitive barrier info."""
from __future__ import annotations
from fastapi import APIRouter, HTTPException
from app import database as db
from app import domain as D
from app import domain_schema as ds

router = APIRouter(tags=["staff"])

@router.get("/api/staff/queue")
def api_staff_queue(limit: int = 24):
    queue = db.build_traffic_light_queue(limit=limit)
    queue["task_cards"] = ds.list_open_task_cards(limit=limit)
    queue["queue_held"] = ds.queue_is_held()
    queue["jobs_queued"] = ds.list_jobs(status=D.JOB_QUEUED, limit=10)
    return queue

@router.post("/api/staff/orders/{order_id}/complete-cup")
def api_staff_complete_cup(order_id: int):
    try:
        order = db.get_customer_order(order_id)
        # ready → pickup confirm (ORCH N7); do not call Middleware
        if order.get("status") in ("ready", D.ORDER_READY, D.ORDER_COMPLETED, "completed"):
            from app.orchestration.engine import confirm_pickup

            pickup = confirm_pickup(order_id)
            return {
                "ok": True,
                "pickup": pickup,
                "order": db.get_customer_order(order_id),
                "queue": db.build_traffic_light_queue(),
            }
        order = db.complete_staff_cup(order_id)
        if order.get("status") == "ready":
            from app.orchestration.engine import confirm_pickup

            confirm_pickup(order_id)
            order = db.get_customer_order(order_id)
        return {"ok": True, "order": order, "queue": db.build_traffic_light_queue()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.get("/api/staff/machine-map")
def api_staff_machine_map():
    return {
        "machine_map": [{"product": k, **v} for k, v in db.MACHINE_BUTTON_MAP.items()],
        "note": "全自動咖啡機：只需按對應數字鍵，不必記食譜",
    }

@router.get("/api/cognitive/barrier")
def api_cognitive_barrier_info():
    stats = db.whatsapp_complaint_stats()
    queue = db.build_traffic_light_queue(limit=5)
    return {
        "title": "認知減負設計 · 防衝突屏障",
        "traffic_light": {
            "name": "紅綠燈排單系統",
            "summary": "AI 在背景算好時間與優先次序，轉成平板上的紅、黃、綠色塊。員工不必記食譜、不必排次序，只需跟著顏色指示按全自動咖啡機。",
            "legend": queue.get("legend"),
            "pending_cups": queue.get("counts", {}).get("total_pending_cups", 0),
        },
        "conflict_barrier": {
            "name": "防衝突屏障",
            "summary": "所有點單經 WebApp；客訴由 WhatsApp AI 處理，阻絕自閉症／認知障礙員工最害怕的突發社交衝突。",
            "channels": {
                "orders": "WebApp 顧客端（禁止櫃檯口頭改單壓力）",
                "complaints": "WhatsApp AI 客服（員工不面對爭執）",
            },
            "stats": stats,
        },
    }

