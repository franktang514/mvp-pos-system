"""Products + product-based daily sales."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app import database as db

router = APIRouter(tags=["products"])

class ProductIn(BaseModel):
    name: str = Field(..., min_length=1)
    price: float = Field(..., ge=0)
    cost: Optional[float] = Field(None, ge=0, description="每杯/單位變動成本；留空則依 Budget plan 以售價 30% 估算")
    category: str = "咖啡"
    is_active: bool = True
    sort_order: int = 0

class ProductUpdate(BaseModel):
    name: Optional[str] = None
    price: Optional[float] = Field(None, ge=0)
    cost: Optional[float] = Field(None, ge=0)
    category: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None

class ProductSaleItem(BaseModel):
    product_id: int
    quantity: int = Field(0, ge=0)
    unit_price: Optional[float] = None
    unit_cost: Optional[float] = None

class DailyWithProductsIn(BaseModel):
    record_date: str
    items: list[ProductSaleItem]
    fixed_cost: float = 0
    notes: str = ""

@router.get("/api/products")
def api_list_products(active_only: bool = False):
    return {"products": db.list_products(active_only=active_only)}

@router.get("/api/products/stats")
def api_product_stats():
    return db.product_stats()

@router.post("/api/products")
def api_create_product(body: ProductIn):
    try:
        return {"ok": True, "product": db.create_product(body.model_dump())}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.put("/api/products/{product_id}")
def api_update_product(product_id: int, body: ProductUpdate):
    try:
        data = body.model_dump(exclude_none=True)
        return {"ok": True, "product": db.update_product(product_id, data)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.delete("/api/products/{product_id}")
def api_delete_product(product_id: int):
    if not db.delete_product(product_id):
        raise HTTPException(status_code=404, detail="找不到產品")
    return {"ok": True}

@router.get("/api/sales/{record_date}")
def api_sales_for_date(record_date: str):
    return {"record_date": record_date, "sales": db.get_sales_for_date(record_date)}

@router.post("/api/records/by-products")
def api_record_by_products(body: DailyWithProductsIn):
    try:
        result = db.save_daily_with_products(body.model_dump())
        return {"ok": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

