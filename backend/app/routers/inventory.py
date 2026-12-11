"""Inventory, store events, procurement, deliveries."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app import database as db

router = APIRouter(tags=["inventory"])

class EventIn(BaseModel):
    event_date: str
    name: str
    impact: str = "medium"
    notes: str = ""

class InventoryAdjustIn(BaseModel):
    ingredient_id: int
    quantity_delta: float
    expiry_date: Optional[str] = None
    notes: str = ""

class DeliveryIn(BaseModel):
    delivery_date: str
    ingredient_name: str
    quantity: float
    unit: str = ""
    quality_score: float = 5
    notes: str = ""

@router.get("/api/inventory")
def api_inventory():
    return {"items": db.inventory_snapshot(), "near_expiry": db.near_expiry_batches(5), "recipes": db.list_recipes()}

@router.get("/api/ingredients")
def api_ingredients():
    return {"ingredients": db.list_ingredients()}

@router.post("/api/inventory/adjust")
def api_inventory_adjust(body: InventoryAdjustIn):
    try:
        item = db.adjust_inventory(body.ingredient_id, body.quantity_delta, body.expiry_date, body.notes)
        return {"ok": True, "item": item}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.get("/api/events")
def api_list_events(start: Optional[str] = None, end: Optional[str] = None):
    return {"events": db.list_events(start=start, end=end)}

@router.post("/api/events")
def api_add_event(body: EventIn):
    return {"ok": True, "event": db.add_event(body.model_dump())}

@router.get("/api/purchase-suggestions")
def api_purchase_suggestions(status: Optional[str] = "pending"):
    return {"suggestions": db.list_purchase_suggestions(status=status)}

@router.post("/api/purchase-suggestions/{sid}/status")
def api_purchase_status(sid: int, status: str = "ordered"):
    if status not in ("pending", "ordered", "dismissed", "received"):
        raise HTTPException(status_code=400, detail="無效狀態")
    if not db.update_purchase_status(sid, status):
        raise HTTPException(status_code=404, detail="找不到建議")
    return {"ok": True}

@router.get("/api/deliveries")
def api_list_deliveries(limit: int = 20):
    return {"deliveries": db.list_deliveries(limit=limit)}

@router.post("/api/deliveries")
def api_add_delivery(body: DeliveryIn):
    return {"ok": True, "delivery": db.add_delivery(body.model_dump())}

