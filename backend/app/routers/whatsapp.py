"""WhatsApp complaint barrier."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app import database as db
from app import ai_agent

router = APIRouter(tags=["whatsapp"])

class WhatsAppComplaintIn(BaseModel):
    customer_name: str = ""
    customer_phone: str = ""
    message: str = Field(..., min_length=1)
    category: str = "general"
    order_id: Optional[int] = None
    order_no: str = ""
    auto_ai: bool = True

class WhatsAppMessageIn(BaseModel):
    content: str = Field(..., min_length=1)
    sender: str = "manager"

class WhatsAppCloseIn(BaseModel):
    manager_note: str = ""

@router.get("/api/whatsapp/complaints")
def api_list_whatsapp(status: Optional[str] = None, limit: int = 50):
    return {"complaints": db.list_whatsapp_complaints(status=status, limit=limit), "stats": db.whatsapp_complaint_stats()}

@router.get("/api/whatsapp/complaints/stats")
def api_whatsapp_stats():
    return db.whatsapp_complaint_stats()

@router.get("/api/whatsapp/complaints/{complaint_id}")
def api_get_whatsapp(complaint_id: int):
    try:
        return db.get_whatsapp_complaint(complaint_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.post("/api/whatsapp/complaints")
def api_create_whatsapp(body: WhatsAppComplaintIn):
    try:
        complaint = db.create_whatsapp_complaint(body.model_dump())
        ai_result = None
        if body.auto_ai:
            ai_result = ai_agent.run_whatsapp_complaint_agent(complaint)
            complaint = ai_result.get("complaint") or db.get_whatsapp_complaint(complaint["id"])
        return {
            "ok": True,
            "complaint": complaint,
            "ai": {
                "reply": (ai_result or {}).get("reply"),
                "severity": (ai_result or {}).get("severity"),
                "needs_manager": (ai_result or {}).get("needs_manager"),
                "internal_note": (ai_result or {}).get("internal_note"),
            } if ai_result else None,
            "barrier": "客訴已由 WhatsApp AI 處理，現場員工無需介入社交衝突",
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/whatsapp/complaints/{complaint_id}/ai-reply")
def api_whatsapp_ai_reply(complaint_id: int):
    try:
        complaint = db.get_whatsapp_complaint(complaint_id)
        return {"ok": True, **ai_agent.run_whatsapp_complaint_agent(complaint)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/whatsapp/complaints/{complaint_id}/messages")
def api_whatsapp_add_message(complaint_id: int, body: WhatsAppMessageIn):
    try:
        if body.sender not in ("manager", "customer"):
            raise ValueError("sender 僅限 manager 或 customer")
        complaint = db.add_whatsapp_message(complaint_id, body.sender, body.content)
        ai_result = None
        if body.sender == "customer":
            ai_result = ai_agent.run_whatsapp_complaint_agent(complaint)
            complaint = ai_result.get("complaint") or complaint
        return {"ok": True, "complaint": complaint, "ai": ai_result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/whatsapp/complaints/{complaint_id}/close")
def api_close_whatsapp(complaint_id: int, body: WhatsAppCloseIn | None = None):
    b = body or WhatsAppCloseIn()
    try:
        return {"ok": True, "complaint": db.close_whatsapp_complaint(complaint_id, manager_note=b.manager_note)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

