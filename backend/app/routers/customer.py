"""Customer orders, menu, order-chat, support."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app import config
from app import database as db
from app import ai_agent
from app import domain as D
from app.orchestration.engine import confirm_and_dispatch

router = APIRouter(tags=["customer"])

class CustomerOrderItemIn(BaseModel):
    product_id: int
    quantity: int = Field(..., ge=1)

class CustomerOrderIn(BaseModel):
    items: list[CustomerOrderItemIn]
    customer_name: str = ""
    notes: str = ""
    accessibility_needs: str = ""
    payment_method: str = "線上付款"
    discount: float = Field(0, ge=0)
    pay_now: bool = True

class PayOrderIn(BaseModel):
    payment_method: str = "線上付款"

class OrderStatusIn(BaseModel):
    status: str
    announced: Optional[bool] = None

class SupportSessionIn(BaseModel):
    customer_name: str = ""
    order_id: Optional[int] = None
    preferred_mode: str = "text"
    subject: str = ""
    message: str = ""
    mode: str = "text"

class SupportMessageIn(BaseModel):
    sender: str
    content: str = Field(..., min_length=1)
    mode: str = "text"

class OrderChatHistoryItem(BaseModel):
    role: str = "user"
    content: str = ""

class OrderChatCartItem(BaseModel):
    product_id: int
    name: str = ""
    quantity: int = Field(1, ge=0)
    unit_price: float = 0

class OrderChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    history: list[OrderChatHistoryItem] = Field(default_factory=list)
    cart: list[OrderChatCartItem] = Field(default_factory=list)
    payment_method: str = "Stripe"
    customer_name: str = ""
    notes: str = ""
    session_id: str = ""

class MenuRecommendationCartItem(BaseModel):
    product_id: int
    quantity: int = Field(1, ge=1, le=20)

class MenuRecommendationIn(BaseModel):
    cart: list[MenuRecommendationCartItem] = Field(default_factory=list, max_length=50)
    preferences: str = Field("", max_length=200)

@router.get("/api/menu")
def api_menu():
    return {"products": db.list_products(active_only=True)}

@router.post("/api/customer/menu-recommendations")
def api_customer_menu_recommendations(body: MenuRecommendationIn):
    return ai_agent.run_menu_recommendations(
        cart=[item.model_dump() for item in body.cart],
        preferences=body.preferences,
        products=db.list_products(active_only=True),
    )

@router.post("/api/customer/order-chat")
def api_customer_order_chat(body: OrderChatIn):
    products = db.list_products(active_only=True)
    try:
        result = ai_agent.run_order_chat(
            body.message.strip(),
            history=[h.model_dump() for h in body.history],
            cart=[c.model_dump() for c in body.cart],
            products=products,
            payment_method=body.payment_method,
            customer_name=body.customer_name,
            notes=body.notes,
        )
        return {
            "ok": True,
            "session_id": body.session_id or "",
            "reply": result.get("reply") or "",
            "actions": result.get("actions") or [],
            "understood": result.get("understood") or "",
            "fallback": bool(result.get("fallback")),
            "meta": result.get("_meta") or {},
            "deepseek_configured": config.deepseek_configured(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"對話點餐失敗：{e}") from e

@router.get("/api/customer/orders")
def api_list_customer_orders(status: Optional[str] = None, active_only: bool = False, limit: int = 50):
    return {"orders": db.list_customer_orders(status=status, active_only=active_only, limit=limit), "stats": db.customer_order_stats()}

@router.get("/api/customer/orders/stats")
def api_customer_order_stats():
    return db.customer_order_stats()

@router.get("/api/customer/orders/{order_id}")
def api_get_customer_order(order_id: int):
    try:
        return db.get_customer_order(order_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.post("/api/customer/orders")
def api_create_customer_order(body: CustomerOrderIn):
    try:
        payload = body.model_dump()
        if body.payment_method == "Stripe":
            payload["pay_now"] = False
        return {"ok": True, "order": db.create_customer_order(payload)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/customer/orders/{order_id}/pay")
async def api_pay_customer_order(order_id: int, body: PayOrderIn | None = None):
    b = body or PayOrderIn()
    try:
        existing = db.get_customer_order(order_id)
        if existing.get("payment_method") == "Stripe":
            raise HTTPException(
                status_code=409,
                detail="Stripe orders can only be marked paid by verified Stripe Checkout confirmation.",
            )
        order = db.pay_customer_order(order_id, b.payment_method)
        orch = None
        if config.ORCH_AUTO_DISPATCH_ON_PAY:
            try:
                orch = await confirm_and_dispatch(order_id)
                order = db.get_customer_order(order_id)
            except Exception as orch_err:
                orch = {"ok": False, "error": str(orch_err)}
        return {
            "ok": True,
            "order": order,
            "orchestration": orch,
            "domain": {
                "store_id": config.STORE_ID,
                "order_status_arch": D.map_legacy_order_status(order.get("status", "")),
            },
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/orders/{order_id}/confirm")
async def api_confirm_order_production(order_id: int):
    try:
        order = db.get_customer_order(order_id)
        if order["status"] == "pending_payment":
            if order.get("payment_method") == "Stripe":
                raise HTTPException(
                    status_code=409,
                    detail="Stripe orders must be paid through verified Stripe Checkout confirmation before production.",
                )
            order = db.pay_customer_order(order_id, order.get("payment_method") or "線上付款")
        result = await confirm_and_dispatch(order_id)
        return {"ok": True, **result, "order": db.get_customer_order(order_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.patch("/api/customer/orders/{order_id}/status")
def api_update_order_status(order_id: int, body: OrderStatusIn):
    try:
        existing = db.get_customer_order(order_id)
        if (
            existing.get("payment_method") == "Stripe"
            and existing["status"] == "pending_payment"
            and db.normalize_order_status(body.status) != "pending_payment"
        ):
            raise HTTPException(
                status_code=409,
                detail="Stripe orders must be paid through verified Stripe Checkout confirmation.",
            )
        return {"ok": True, "order": db.update_customer_order_status(order_id, body.status, announced=body.announced)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/customer/orders/{order_id}/announce")
def api_mark_order_announced(order_id: int):
    try:
        return {"ok": True, "order": db.mark_order_announced(order_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.get("/api/support/sessions")
def api_list_support(status: Optional[str] = "open", limit: int = 50):
    return {"sessions": db.list_support_sessions(status=status, limit=limit)}

@router.get("/api/support/sessions/{session_id}")
def api_get_support(session_id: int):
    try:
        return db.get_support_session(session_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

@router.post("/api/support/sessions")
def api_create_support(body: SupportSessionIn):
    try:
        return {"ok": True, "session": db.create_support_session(body.model_dump())}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/support/sessions/{session_id}/messages")
def api_add_support_message(session_id: int, body: SupportMessageIn):
    try:
        return {"ok": True, "session": db.add_support_message(session_id, body.sender, body.content, mode=body.mode)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.post("/api/support/sessions/{session_id}/close")
def api_close_support(session_id: int):
    try:
        return {"ok": True, "session": db.close_support_session(session_id)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

