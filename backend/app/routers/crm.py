"""CRM: reviews, members, coupons, promo."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app import database as db

router = APIRouter(tags=["crm"])

class ReviewIn(BaseModel):
    platform: str = "Google Maps"
    author: str = "匿名"
    rating: Optional[float] = None
    content: str
    review_date: Optional[str] = None
    sentiment: str = ""

class ReviewReplyIn(BaseModel):
    reply_draft: str
    status: str = "drafted"

class MemberIn(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    segment: str = "一般"
    total_spend: float = 0
    visit_count: int = 0
    avg_ticket: float = 0
    favorite_product: str = ""
    last_visit: Optional[str] = None
    prefer_channel: str = "WhatsApp"
    notes: str = ""

@router.get("/api/reviews")
def api_list_reviews(status: Optional[str] = None, platform: Optional[str] = None):
    return {"reviews": db.list_reviews(status=status, platform=platform), "stats": db.review_stats()}

@router.post("/api/reviews")
def api_add_review(body: ReviewIn):
    return {"ok": True, "review": db.add_review(body.model_dump())}

@router.post("/api/reviews/{review_id}/reply")
def api_review_reply(review_id: int, body: ReviewReplyIn):
    try:
        return {"ok": True, "review": db.update_review_reply(review_id, body.reply_draft, status=body.status)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.get("/api/members")
def api_list_members(segment: Optional[str] = None):
    return {"members": db.list_members(segment=segment)}

@router.post("/api/members")
def api_add_member(body: MemberIn):
    return {"ok": True, "member": db.add_member(body.model_dump())}

@router.get("/api/coupons")
def api_list_coupons(status: Optional[str] = None):
    return {"coupons": db.list_coupons(status=status)}

@router.post("/api/coupons/{coupon_id}/status")
def api_coupon_status(coupon_id: int, status: str = "sent"):
    if status not in ("draft", "sent", "redeemed", "expired", "dismissed"):
        raise HTTPException(status_code=400, detail="無效狀態")
    try:
        return {"ok": True, "coupon": db.update_coupon_status(coupon_id, status)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.get("/api/promo-copies")
def api_promo_copies():
    return {"copies": db.list_promo_copies()}

@router.get("/api/crm/snapshot")
def api_crm_snapshot():
    return db.crm_snapshot()

