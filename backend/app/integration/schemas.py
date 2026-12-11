"""Pydantic schemas — Middleware contracts (ARCH / MW)."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class JobParams(BaseModel):
    cup_size: Optional[str] = None
    espresso_shots: Optional[int] = None
    milk_type: Optional[str] = None
    temperature_c: Optional[int] = None
    sweetness_level: Optional[str] = None
    extra: dict[str, Any] = Field(default_factory=dict)


class OrderItemIntent(BaseModel):
    order_item_id: int
    sku_code: str = ""
    name: str
    qty: int = 1
    recipe_id: str
    params: JobParams = Field(default_factory=JobParams)
    unit_price: float = 0


class OrderConfirmedEvent(BaseModel):
    order_id: int
    store_id: str = "STORE-HK-001"
    channel: str = "qr_web"
    status: str = "paid"
    priority: int = 100
    idempotency_key: str
    items: list[OrderItemIntent]
    callback_url: Optional[str] = None


class EnqueueResult(BaseModel):
    status: str = "ACCEPTED"
    order_id: int
    job_ids: list[str]
    queue_position: int = 0
    estimated_wait_seconds: int = 90
    idempotent_hit: bool = False


class StartJobCommand(BaseModel):
    job_id: str
    recipe_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str


class JobStatusEvent(BaseModel):
    job_id: str
    status: str  # queued|started|in_progress|completed|error|cancelled
    error_code: Optional[str] = None
    progress: Optional[int] = None
    ts: Optional[str] = None
    raw_vendor_code: Optional[str] = None
