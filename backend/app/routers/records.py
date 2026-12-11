"""Daily records + analytics."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app import database as db

router = APIRouter(tags=["records"])

class DailyRecordIn(BaseModel):
    record_date: str = Field(..., description="YYYY-MM-DD")
    cups: int = Field(..., ge=0)
    avg_price: float = Field(0, ge=0)
    revenue: Optional[float] = None
    cogs: float = 0
    fixed_cost: float = 0
    notes: str = ""

@router.get("/api/records")
def api_list_records(start: Optional[str] = None, end: Optional[str] = None, limit: int = 365):
    return {"records": db.list_records(start=start, end=end, limit=limit)}

@router.post("/api/records")
def api_upsert_record(body: DailyRecordIn):
    try:
        row = db.add_or_update_record(body.model_dump())
        return {"ok": True, "record": row}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.delete("/api/records/{record_id}")
def api_delete_record(record_id: int):
    if not db.delete_record(record_id):
        raise HTTPException(status_code=404, detail="找不到該筆資料")
    return {"ok": True}

@router.get("/api/summary")
def api_summary():
    return db.summary_stats()

@router.get("/api/analytics/daily")
def api_daily_analytics(date: Optional[str] = None):
    try:
        return db.daily_analytics(date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

