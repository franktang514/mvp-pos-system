"""Receipts (POS financial documents)."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app import database as db

router = APIRouter(tags=["receipts"])

class ReceiptItemIn(BaseModel):
    product_id: int
    quantity: int = Field(..., ge=1)
    unit_price: Optional[float] = Field(None, ge=0)

class ReceiptIn(BaseModel):
    items: list[ReceiptItemIn]
    receipt_date: Optional[str] = None
    payment_method: str = "現金"
    discount: float = Field(0, ge=0)
    customer_name: str = ""
    notes: str = ""

@router.get("/api/receipts")
def api_list_receipts(start: Optional[str] = None, end: Optional[str] = None, status: Optional[str] = None, limit: int = 100):
    return {"receipts": db.list_receipts(start=start, end=end, status=status, limit=limit)}

@router.get("/api/receipts/summary")
def api_receipt_summary(receipt_date: Optional[str] = None):
    return db.receipt_day_summary(receipt_date)

@router.get("/api/receipts/{receipt_id}")
def api_get_receipt(receipt_id: int):
    try:
        return db.get_receipt(receipt_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.post("/api/receipts")
def api_create_receipt(body: ReceiptIn):
    try:
        receipt = db.create_receipt(body.model_dump())
        return {"ok": True, "receipt": receipt}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/receipts/{receipt_id}/void")
def api_void_receipt(receipt_id: int):
    try:
        receipt = db.void_receipt(receipt_id)
        return {"ok": True, "receipt": receipt}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

