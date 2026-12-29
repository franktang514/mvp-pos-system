"""
AI Agent：DeepSeek 驅動
- 精準銷量預測 + 備料建議 + 即期品推銷
- 自動叫貨與智能採購
- 食材配送最佳化
- 社群評價回覆 + 節慶促銷文案
- 會員精準行銷 + 個性化優惠券
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any

from openai import OpenAI

from app import config
from app import database as db

logger = logging.getLogger("ai_coffee.ai_agent")


def _client() -> OpenAI | None:
    if not config.deepseek_configured():
        return None
    return OpenAI(
        api_key=config.DEEPSEEK_API_KEY,
        base_url=config.DEEPSEEK_BASE_URL,
    )


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return {"raw_text": text, "parse_error": True}


def chat_json(system: str, user: str, temperature: float = 0.3) -> dict[str, Any]:
    return chat_messages_json(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=temperature,
    )


def chat_messages_json(
    messages: list[dict[str, str]],
    temperature: float = 0.3,
) -> dict[str, Any]:
    """Multi-turn chat → JSON object (DeepSeek OpenAI-compatible)."""
    client = _client()
    if client is None:
        raise RuntimeError(
            "尚未設定 DEEPSEEK_API_KEY。請在專案根目錄 .env 填入金鑰後重啟 ./be"
        )
    resp = client.chat.completions.create(
        model=config.DEEPSEEK_MODEL,
        messages=messages,
        temperature=temperature,
        response_format={"type": "json_object"},
    )
    content = resp.choices[0].message.content or "{}"
    result = _extract_json(content)
    result["_meta"] = {
        "model": config.DEEPSEEK_MODEL,
        "provider": "deepseek",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    return result


MENU_RECOMMENDATION_SYSTEM = """你是咖啡店的智能菜單推薦員，使用簡潔、自然的繁體中文。
依顧客目前購物車、口味備註及菜單推薦最多 3 項尚未加入購物車的商品。
只能推薦提供的菜單品項，不能虛構折扣、成分、功效或過敏資訊。
每項推薦理由簡短且具體；若資訊不足，依菜單品項作一般搭配推薦。
只輸出 JSON，不要 markdown，格式如下：
{
  "title": "為你推薦",
  "summary": "簡短總結",
  "recommendations": [
    {"product_id": 1, "reason": "推薦理由", "suggested_quantity": 1}
  ]
}
"""


def _fallback_menu_recommendations(
    products: list[dict[str, Any]],
    cart_ids: set[int],
) -> dict[str, Any]:
    candidates = [p for p in products if int(p["id"]) not in cart_ids]
    candidates.sort(key=lambda p: (int(p.get("sort_order") or 0), int(p["id"])))
    return {
        "title": "今日人氣推薦",
        "summary": "先為你挑選幾款店內商品，看看有沒有喜歡的。",
        "recommendations": [
            {
                "product_id": int(p["id"]),
                "name": p.get("name"),
                "price": p.get("price"),
                "category": p.get("category"),
                "reason": "店內精選，歡迎試試。",
                "suggested_quantity": 1,
            }
            for p in candidates[:3]
        ],
        "fallback": True,
        "_meta": {"provider": "local", "model": "rule-engine"},
    }


def run_menu_recommendations(
    *,
    cart: list[dict[str, Any]] | None = None,
    preferences: str = "",
    products: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Recommend available menu items using DeepSeek, with a deterministic fallback."""
    products = products if products is not None else db.list_products(active_only=True)
    cart = cart or []
    cart_ids: set[int] = set()
    for item in cart:
        try:
            cart_ids.add(int(item.get("product_id")))
        except (TypeError, ValueError):
            continue

    if not products:
        return {
            "title": "今日暫無推薦",
            "summary": "目前沒有上架商品。",
            "recommendations": [],
            "fallback": True,
            "_meta": {"provider": "local", "model": "rule-engine"},
        }

    valid_products = {int(p["id"]): p for p in products if p.get("id") is not None}
    menu = [
        {
            "id": product_id,
            "name": str(p.get("name") or ""),
            "price": p.get("price"),
            "category": p.get("category") or "",
        }
        for product_id, p in valid_products.items()
    ]
    cart_context = []
    for item in cart:
        try:
            product_id = int(item.get("product_id"))
            quantity = int(item.get("quantity") or 1)
        except (TypeError, ValueError):
            continue
        product = valid_products.get(product_id)
        if product:
            cart_context.append(
                {
                    "name": str(product.get("name") or ""),
                    "quantity": max(1, min(20, quantity)),
                }
            )
    context = {
        "menu": menu,
        "cart": cart_context,
        "preferences": str(preferences or "").strip()[:200],
    }

    try:
        result = chat_json(
            MENU_RECOMMENDATION_SYSTEM,
            json.dumps(context, ensure_ascii=False),
            temperature=0.4,
        )
    except Exception:
        logger.exception("DeepSeek menu recommendation failed; using local fallback")
        return _fallback_menu_recommendations(products, cart_ids)

    recommendations = []
    raw_recommendations = result.get("recommendations")
    if isinstance(raw_recommendations, list):
        for item in raw_recommendations:
            if not isinstance(item, dict):
                continue
            try:
                product_id = int(item.get("product_id"))
            except (TypeError, ValueError):
                continue
            if product_id not in valid_products or product_id in cart_ids:
                continue
            product = valid_products[product_id]
            try:
                quantity = int(item.get("suggested_quantity") or 1)
            except (TypeError, ValueError):
                quantity = 1
            recommendations.append(
                {
                    "product_id": product_id,
                    "name": product.get("name"),
                    "price": product.get("price"),
                    "category": product.get("category"),
                    "reason": str(item.get("reason") or "店內精選，歡迎試試。")[:120],
                    "suggested_quantity": max(1, min(3, quantity)),
                }
            )
            if len(recommendations) == 3:
                break

    if not recommendations:
        logger.warning("DeepSeek returned no valid menu recommendations; using local fallback")
        return _fallback_menu_recommendations(products, cart_ids)

    return {
        "title": str(result.get("title") or "為你推薦")[:60],
        "summary": str(result.get("summary") or "依照你的選擇，看看這幾款推薦。")[:200],
        "recommendations": recommendations,
        "fallback": False,
        "_meta": result.get("_meta") or {
            "provider": "deepseek",
            "model": config.DEEPSEEK_MODEL,
        },
    }


PERFORMANCE_SUMMARY_SYSTEM = """你是咖啡店營運分析員。根據提供的今日 POS 數據，寫一份給店長看的繁體中文成效摘要。
數據可能是營業日尚未結束的即時數字。只分析提供的數據，不要編造營收、目標、原因或保證。
沒有銷售數據時要明確說明，不要把零數據推斷為營運失敗。
只輸出 JSON：
{
  "summary": "一至兩句今日成效摘要",
  "highlights": ["最多三項有數據支持的觀察"],
  "actions": ["最多三項具體、可執行的營運建議"]
}
"""


def _performance_summary_fallback(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") or {}
    revenue = float(summary.get("revenue") or 0)
    cups = int(summary.get("cups") or 0)
    receipts = int(summary.get("paid_count") or 0)
    gross_profit = float(summary.get("gross_profit") or 0)
    if not revenue and not cups and not receipts:
        headline = "今日尚無已記錄的銷售數據。"
        highlights = ["目前沒有可供分析的營收、杯數或收據資料。"]
        actions = ["確認 POS 收據或每日結帳資料已同步。"]
    else:
        headline = (
            f"截至目前營收 HK${revenue:,.0f}，售出 {cups} 杯、"
            f"{receipts} 張已付款收據，毛利 HK${gross_profit:,.0f}。"
        )
        highlights = []
        top = report.get("top_by_qty")
        if top:
            highlights.append(f"銷量領先品項是 {top['name']}（{top['qty']} 杯）。")
        peak = report.get("peak_hour")
        if peak:
            highlights.append(f"目前尖峰時段為 {peak['label']}。")
        if not highlights:
            highlights.append("目前銷售數據尚不足以識別熱門品項或尖峰時段。")
        actions = []
        if top:
            actions.append(f"留意 {top['name']} 的原料與備貨，避免尖峰時段缺貨。")
        if peak:
            actions.append(f"尖峰時段 {peak['label']} 前確認人手與出品備料。")
        if not actions:
            actions.append("累積更多 POS 銷售紀錄後再比較品項與時段表現。")

    return {
        "date": report.get("date") or date.today().isoformat(),
        "metrics": {
            "revenue": revenue,
            "cups": cups,
            "receipts": receipts,
            "gross_profit": gross_profit,
        },
        "summary": headline,
        "highlights": highlights[:3],
        "actions": actions[:3],
        "fallback": True,
        "_meta": {
            "provider": "local",
            "model": "rule-engine",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def run_business_performance_summary(report: dict[str, Any]) -> dict[str, Any]:
    """Summarize today's POS analytics with DeepSeek or a transparent local fallback."""
    daily = report.get("summary") or {}
    metrics = {
        "revenue": float(daily.get("revenue") or 0),
        "cups": int(daily.get("cups") or 0),
        "paid_receipts": int(daily.get("paid_count") or 0),
        "gross_profit": float(daily.get("gross_profit") or 0),
        "average_ticket": float(daily.get("avg_ticket") or 0),
    }
    context = {
        "date": report.get("date") or date.today().isoformat(),
        "sales_source": report.get("source"),
        "metrics": metrics,
        "top_items": [
            {
                "name": item.get("name"),
                "cups": item.get("qty"),
                "revenue": item.get("revenue"),
            }
            for item in (report.get("popular_items") or [])[:5]
        ],
        "peak_hour": report.get("peak_hour"),
        "daily_insights": (report.get("insights") or [])[:5],
        "seven_day_trend": (report.get("week_trend") or [])[-7:],
    }
    try:
        result = chat_json(
            PERFORMANCE_SUMMARY_SYSTEM,
            json.dumps(context, ensure_ascii=False, default=str),
            temperature=0.25,
        )
    except Exception:
        logger.exception("DeepSeek performance summary failed; using local summary")
        return _performance_summary_fallback(report)

    headline = str(result.get("summary") or "").strip()
    if not headline:
        logger.warning("DeepSeek returned an empty performance summary; using local summary")
        return _performance_summary_fallback(report)

    def clean_points(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [
            str(item).strip()[:160]
            for item in value
            if isinstance(item, str) and item.strip()
        ][:3]

    return {
        "date": context["date"],
        "metrics": {
            "revenue": metrics["revenue"],
            "cups": metrics["cups"],
            "receipts": metrics["paid_receipts"],
            "gross_profit": metrics["gross_profit"],
        },
        "summary": headline[:500],
        "highlights": clean_points(result.get("highlights")),
        "actions": clean_points(result.get("actions")),
        "fallback": False,
        "_meta": result.get("_meta") or {
            "provider": "deepseek",
            "model": config.DEEPSEEK_MODEL,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def build_business_context(
    weather: str | None = None,
    horizon_days: int = 7,
) -> dict[str, Any]:
    """彙整 POS、庫存、活動、即期品，供 Agent 使用。"""
    today = date.today().isoformat()
    end = (date.today() + timedelta(days=horizon_days)).isoformat()
    week_ago = (date.today() - timedelta(days=14)).isoformat()

    sales = db.list_records(start=week_ago, end=today, limit=30)
    # 收據品項
    receipt_items: list[dict] = []
    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT ri.product_name, SUM(ri.quantity) AS qty,
                   SUM(ri.line_total) AS revenue
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE r.status='paid' AND r.receipt_date >= ?
            GROUP BY ri.product_name
            ORDER BY qty DESC
            """,
            (week_ago,),
        ).fetchall()
        receipt_items = [dict(r) for r in rows]

        hourly = conn.execute(
            """
            SELECT CAST(substr(created_at, 12, 2) AS INTEGER) AS hour,
                   SUM(cups) AS cups, COUNT(*) AS orders
            FROM receipts
            WHERE status='paid' AND receipt_date >= ?
            GROUP BY hour ORDER BY hour
            """,
            (week_ago,),
        ).fetchall()
        hourly = [dict(r) for r in hourly]

    inv = db.inventory_snapshot()
    events = db.list_events(start=today, end=end)
    near = db.near_expiry_batches(within_days=5)
    recipes = db.list_recipes()
    products = db.list_products(active_only=True)
    deliveries = db.list_deliveries(limit=20)

    return {
        "store": {
            "name": config.STORE_NAME,
            "city": config.STORE_CITY,
            "today": today,
            "horizon_days": horizon_days,
            "weather_note": weather or "未提供（請依香港常見天氣合理假設）",
        },
        "pos_daily_records_recent": sales[:14],
        "pos_product_totals_14d": receipt_items,
        "pos_hourly_pattern": hourly,
        "products": [
            {"id": p["id"], "name": p["name"], "price": p["price"], "cost": p["cost"]}
            for p in products
        ],
        "inventory": inv,
        "near_expiry": near,
        "upcoming_events": events,
        "recipes_bom": recipes,
        "recent_deliveries": deliveries,
    }


# ---------- Agent 1: 銷量預測 ----------

FORECAST_SYSTEM = """你是 AI Coffee 咖啡館的營運 AI Agent，專精「精準銷量預測」。
你會收到 POS 銷售、庫存、節慶活動、天氣說明與產品配方（BOM）。
請輸出嚴格 JSON（不要 markdown），結構如下：
{
  "summary": "一段中文總結",
  "horizon_days": 7,
  "daily_forecast": [
    {
      "date": "YYYY-MM-DD",
      "weather_assumption": "晴/雨/炎熱…",
      "event_impact": "無或活動名",
      "expected_cups": 0,
      "expected_revenue_hkd": 0,
      "peak_hours": ["08:00-10:00"],
      "product_demand": [
        {"product_name": "Latte", "qty": 0, "confidence": 0.0}
      ]
    }
  ],
  "ingredient_usage": [
    {
      "ingredient_name": "鮮奶",
      "unit": "L",
      "total_needed": 0,
      "daily_avg": 0,
      "notes": ""
    }
  ],
  "prep_plan": [
    {
      "shift": "早班/午班/晚班",
      "actions": ["備料項目…"],
      "priority": "high|medium|low"
    }
  ],
  "near_expiry_actions": [
    {
      "ingredient_name": "",
      "batch_expiry": "YYYY-MM-DD",
      "quantity": 0,
      "unit": "",
      "suggestion_type": "促銷|加價購|套餐|調撥|優先出清",
      "promo_idea": "具體話術或促銷方案",
      "expected_waste_reduction_pct": 0
    }
  ],
  "risks": ["缺料風險…"],
  "opportunities": ["增收機會…"]
}
規則：數字要合理、以數據為依據；港幣 HKD；語言用繁體中文。"""


def run_sales_forecast_agent(
    weather: str | None = None,
    horizon_days: int = 7,
    extra_notes: str = "",
) -> dict[str, Any]:
    ctx = build_business_context(weather=weather, horizon_days=horizon_days)
    user = json.dumps(
        {
            "task": "精準銷量預測 + 食材用量 + 備料/進貨建議 + 即期品銷售建議",
            "context": ctx,
            "extra_notes": extra_notes,
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        result = chat_json(FORECAST_SYSTEM, user)
        result["context_snapshot"] = {
            "near_expiry_count": len(ctx["near_expiry"]),
            "events": ctx["upcoming_events"],
            "inventory_items": len(ctx["inventory"]),
        }
        db.save_agent_run("forecast", result)
        return result
    except RuntimeError:
        # 無 API key：規則引擎 fallback
        fb = _fallback_forecast(ctx, horizon_days)
        db.save_agent_run("forecast_fallback", fb)
        return fb


# ---------- Agent 2: 智能採購 ----------

PROCUREMENT_SYSTEM = """你是 AI Coffee 的智能採購 AI Agent。
根據即時庫存、保存期限、銷售預測與供應節奏，產生叫貨建議。
輸出嚴格 JSON：
{
  "summary": "中文總結",
  "order_timing": "建議下單時機說明",
  "purchase_list": [
    {
      "ingredient_name": "",
      "unit": "",
      "current_stock": 0,
      "reorder_point": 0,
      "suggested_qty": 0,
      "reason": "",
      "priority": "urgent|high|medium|low",
      "shelf_life_days": 0,
      "estimated_cost_hkd": 0,
      "preferred_delivery_date": "YYYY-MM-DD"
    }
  ],
  "auto_reminders": [
    {"when": "今天/明天/本週五", "message": "提醒內容"}
  ],
  "freshness_notes": ["保存與輪轉建議"],
  "total_estimated_cost_hkd": 0
}
語言：繁體中文。"""


def run_procurement_agent(
    weather: str | None = None,
    horizon_days: int = 7,
    extra_notes: str = "",
) -> dict[str, Any]:
    ctx = build_business_context(weather=weather, horizon_days=horizon_days)
    user = json.dumps(
        {
            "task": "自動叫貨與智能採購建議清單",
            "context": ctx,
            "extra_notes": extra_notes,
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        result = chat_json(PROCUREMENT_SYSTEM, user)
        # 同步寫入建議表
        if isinstance(result.get("purchase_list"), list):
            db.save_purchase_suggestions(result["purchase_list"], source="ai_agent")
        db.save_agent_run("procurement", result)
        return result
    except RuntimeError:
        fb = _fallback_procurement(ctx)
        db.save_purchase_suggestions(fb.get("purchase_list") or [], source="fallback")
        db.save_agent_run("procurement_fallback", fb)
        return fb


# ---------- Agent 3: 配送最佳化 ----------

DELIVERY_SYSTEM = """你是 AI Coffee 的食材配送最佳化 AI Agent。
學習歷史配送與鮮度需求，建議最適送貨時機與數量，降低報廢與品質下滑。
輸出嚴格 JSON：
{
  "summary": "中文總結",
  "delivery_plan": [
    {
      "ingredient_name": "",
      "unit": "",
      "quantity": 0,
      "preferred_delivery_datetime": "YYYY-MM-DD HH:MM",
      "reason": "",
      "storage_tip": "",
      "priority": "high|medium|low"
    }
  ],
  "schedule_by_day": [
    {
      "date": "YYYY-MM-DD",
      "windows": ["07:00-09:00"],
      "items": ["鮮奶 10L", "咖啡豆 2kg"],
      "notes": ""
    }
  ],
  "freshness_rules": ["先進先出…"],
  "waste_reduction_tips": ["…"]
}
語言：繁體中文。"""


def run_delivery_agent(
    weather: str | None = None,
    horizon_days: int = 7,
    extra_notes: str = "",
) -> dict[str, Any]:
    ctx = build_business_context(weather=weather, horizon_days=horizon_days)
    user = json.dumps(
        {
            "task": "食材配送最佳化：時機、數量、鮮度",
            "context": ctx,
            "extra_notes": extra_notes,
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        result = chat_json(DELIVERY_SYSTEM, user)
        db.save_agent_run("delivery", result)
        return result
    except RuntimeError:
        fb = _fallback_delivery(ctx)
        db.save_agent_run("delivery_fallback", fb)
        return fb


# ---------- Rule-based fallback（無 API key 仍可用） ----------


def _fallback_forecast(ctx: dict, horizon_days: int) -> dict[str, Any]:
    products = ctx.get("pos_product_totals_14d") or []
    total_qty = sum(int(p.get("qty") or 0) for p in products) or 100
    days = max(1, min(14, len(ctx.get("pos_daily_records_recent") or []) or 7))
    daily_cups = max(40, round(total_qty / days)) if products else 100
    inv = {i["name"]: i for i in ctx.get("inventory") or []}

    product_demand = []
    for p in products[:8]:
        share = int(p["qty"]) / total_qty if total_qty else 0
        product_demand.append(
            {
                "product_name": p["product_name"],
                "qty": round(daily_cups * share),
                "confidence": 0.55,
            }
        )
    if not product_demand:
        product_demand = [
            {"product_name": "Latte", "qty": round(daily_cups * 0.35), "confidence": 0.4},
            {"product_name": "Americano", "qty": round(daily_cups * 0.3), "confidence": 0.4},
            {"product_name": "Cappuccino", "qty": round(daily_cups * 0.2), "confidence": 0.4},
        ]

    daily = []
    for i in range(horizon_days):
        d = (date.today() + timedelta(days=i)).isoformat()
        weekend = (date.today() + timedelta(days=i)).weekday() >= 5
        factor = 1.2 if weekend else 1.0
        # 活動加成
        events = [e for e in ctx.get("upcoming_events") or [] if e.get("event_date") == d]
        if events:
            factor *= 1.15
        cups = round(daily_cups * factor)
        daily.append(
            {
                "date": d,
                "weather_assumption": ctx["store"].get("weather_note") or "一般",
                "event_impact": events[0]["name"] if events else "無",
                "expected_cups": cups,
                "expected_revenue_hkd": cups * 32,
                "peak_hours": ["08:00-10:00", "12:00-14:00", "17:00-19:00"],
                "product_demand": [
                    {
                        **pd,
                        "qty": round(pd["qty"] * factor),
                    }
                    for pd in product_demand
                ],
            }
        )

    # 食材用量粗估（配方）
    recipes = ctx.get("recipes_bom") or []
    usage_map: dict[str, float] = {}
    unit_map: dict[str, str] = {}
    for day in daily:
        for pd in day["product_demand"]:
            for r in recipes:
                if r["product_name"] == pd["product_name"]:
                    usage_map[r["ingredient_name"]] = usage_map.get(
                        r["ingredient_name"], 0
                    ) + pd["qty"] * float(r["amount_per_unit"])
                    unit_map[r["ingredient_name"]] = r["unit"]

    ingredient_usage = [
        {
            "ingredient_name": k,
            "unit": unit_map.get(k, "unit"),
            "total_needed": round(v, 2),
            "daily_avg": round(v / horizon_days, 2),
            "notes": "規則引擎估算（未接 DeepSeek）",
        }
        for k, v in usage_map.items()
    ]

    near_actions = []
    for b in ctx.get("near_expiry") or []:
        near_actions.append(
            {
                "ingredient_name": b["ingredient_name"],
                "batch_expiry": b["expiry_date"],
                "quantity": b["quantity"],
                "unit": b["unit"],
                "suggestion_type": "促銷",
                "promo_idea": f"優先使用{b['ingredient_name']}推出限時加價購或第二杯半價，{b['expiry_date']}前出清",
                "expected_waste_reduction_pct": 40,
            }
        )

    return {
        "summary": "（離線規則模式）依近 14 日 POS 與庫存粗估未來需求。請在 .env 設定 DEEPSEEK_API_KEY 以啟用完整 AI Agent。",
        "horizon_days": horizon_days,
        "daily_forecast": daily,
        "ingredient_usage": ingredient_usage,
        "prep_plan": [
            {
                "shift": "早班",
                "actions": ["檢查鮮奶/豆類庫存", "預泡冷萃", "備齊杯蓋耗材"],
                "priority": "high",
            },
            {
                "shift": "午班",
                "actions": ["依銷量補奶與糖漿", "即期品優先出杯"],
                "priority": "medium",
            },
        ],
        "near_expiry_actions": near_actions,
        "risks": [
            f"{name} 低於安全庫存"
            for name, i in inv.items()
            if float(i.get("on_hand") or 0) <= float(i.get("reorder_point") or 0)
        ]
        or ["目前未偵測到嚴重缺料（規則模式）"],
        "opportunities": ["週末提高熱門飲品備料 20%", "即期品搭配加價購"],
        "fallback": True,
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def _fallback_procurement(ctx: dict) -> dict[str, Any]:
    purchase = []
    for item in ctx.get("inventory") or []:
        on_hand = float(item.get("on_hand") or 0)
        rp = float(item.get("reorder_point") or 0)
        if on_hand <= rp * 1.2:
            gap = max(rp * 2 - on_hand, item.get("reorder_qty") or rp)
            purchase.append(
                {
                    "ingredient_name": item["name"],
                    "unit": item["unit"],
                    "current_stock": on_hand,
                    "reorder_point": rp,
                    "suggested_qty": round(gap, 2),
                    "reason": "低於或接近安全庫存",
                    "priority": "urgent" if on_hand <= rp else "high",
                    "shelf_life_days": item.get("shelf_life_days") or 7,
                    "estimated_cost_hkd": round(
                        gap * float(item.get("unit_cost") or 0), 1
                    ),
                    "preferred_delivery_date": (
                        date.today() + timedelta(days=1)
                    ).isoformat(),
                }
            )
    total = sum(p["estimated_cost_hkd"] for p in purchase)
    return {
        "summary": "（離線規則模式）依安全庫存產生叫貨清單。設定 DeepSeek API 後可獲得更精準建議。",
        "order_timing": "建議今日或明日上午下單，避開尖峰收貨時段。",
        "purchase_list": purchase,
        "auto_reminders": [
            {"when": "今天 16:00", "message": "確認明日到貨清單與冷藏空間"},
            {"when": "到貨當日", "message": "驗收後登記批次與效期（先進先出）"},
        ],
        "freshness_notes": ["鮮奶/乳製品優先短效批次", "咖啡豆密封避光"],
        "total_estimated_cost_hkd": round(total, 1),
        "fallback": True,
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


# ---------- Agent 4: 社群評價 + 節慶文案 ----------

SOCIAL_SYSTEM = """你是 AI Coffee 咖啡館的社群與口碑 AI Agent。
任務：
1) 監控 Google Maps / Facebook 顧客評價，為每則待回覆評價生成得體回覆（繁體中文、親切專業、可承認不足並提出改善）。
2) 依即將到來的節慶/活動自動生成多平台促銷文案。

輸出嚴格 JSON：
{
  "summary": "總結",
  "review_replies": [
    {
      "review_id": 0,
      "platform": "Google Maps|Facebook",
      "author": "",
      "sentiment": "positive|neutral|negative",
      "priority": "high|medium|low",
      "reply": "準備直接貼上的回覆全文",
      "internal_note": "內部注意事項"
    }
  ],
  "festival_promos": [
    {
      "occasion": "母親節/週末市集/中秋…",
      "platform": "Facebook|Instagram|Google 商家帖子",
      "title": "標題",
      "body": "貼文正文",
      "hashtags": ["#AICoffee", "#香港咖啡"],
      "cta": "行動呼籲",
      "best_post_time": "建議發文時間"
    }
  ],
  "reputation_tips": ["口碑經營建議"]
}
規則：差評優先、語氣誠懇不辯護；好評感謝並輕柔邀請回訪；勿承諾無法兌現的賠償。"""


def run_social_agent(
    weather: str | None = None,
    horizon_days: int = 7,
    extra_notes: str = "",
    festival: str | None = None,
) -> dict[str, Any]:
    ctx = build_business_context(weather=weather, horizon_days=horizon_days)
    reviews = db.list_reviews(status=None, limit=20)
    pending = [r for r in reviews if r.get("status") == "pending"]
    events = ctx.get("upcoming_events") or []
    user = json.dumps(
        {
            "task": "社群評價回覆 + 節慶促銷文案",
            "store": ctx["store"],
            "pending_reviews": pending or reviews[:6],
            "upcoming_events": events,
            "focus_festival": festival or extra_notes or "依即將到來的活動與香港節慶",
            "products": ctx.get("products"),
            "extra_notes": extra_notes,
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        result = chat_json(SOCIAL_SYSTEM, user, temperature=0.45)
        _apply_social_result(result)
        db.save_agent_run("social", result)
        return result
    except RuntimeError:
        fb = _fallback_social(pending or reviews[:6], events, festival or extra_notes)
        _apply_social_result(fb)
        db.save_agent_run("social_fallback", fb)
        return fb


def _apply_social_result(result: dict[str, Any]) -> None:
    for item in result.get("review_replies") or []:
        rid = item.get("review_id")
        reply = item.get("reply") or ""
        if rid and reply:
            try:
                db.update_review_reply(
                    int(rid),
                    reply,
                    status="drafted",
                    sentiment=item.get("sentiment"),
                )
            except ValueError:
                continue
    promos = result.get("festival_promos") or []
    if promos:
        db.save_promo_copies(promos)


# ---------- Agent 5: 精準行銷 / 個性化優惠券 ----------

MARKETING_SYSTEM = """你是 AI Coffee 的精準行銷 AI Agent。
依會員分群與消費習慣（到店頻率、客單、最愛飲品、沉睡天數、通路偏好），
為每位會員生成個性化優惠券與發送文案（WhatsApp/SMS/Email/Facebook）。

輸出嚴格 JSON：
{
  "summary": "總結",
  "segments_insight": [
    {"segment": "高頻上班族", "strategy": "策略說明", "offer_logic": "為什麼這樣優惠"}
  ],
  "personalized_coupons": [
    {
      "member_id": 0,
      "member_name": "",
      "segment": "",
      "title": "優惠券標題",
      "discount_type": "percent|amount|bogo|free_upgrade",
      "discount_value": 0,
      "code": "可留空由系統生成",
      "valid_until": "YYYY-MM-DD",
      "channel": "WhatsApp|SMS|Email|Facebook",
      "message_body": "可直接發送的訊息（含稱呼、優惠、使用方式、有效期）",
      "goal": "回訪|提升客單|清貨|拉新分享"
    }
  ],
  "campaign_calendar": [
    {"date": "YYYY-MM-DD", "action": "發送/追蹤", "target_segment": ""}
  ],
  "kpis": ["預期開啟率/回訪率等建議指標"]
}
規則：沉睡會員要更大力度；VIP 偏體驗/新品；價格敏感用小額折扣；勿過度折價傷品牌。繁體中文。"""


def run_marketing_agent(
    weather: str | None = None,
    horizon_days: int = 7,
    extra_notes: str = "",
    festival: str | None = None,
) -> dict[str, Any]:
    ctx = build_business_context(weather=weather, horizon_days=horizon_days)
    members = db.list_members()
    user = json.dumps(
        {
            "task": "精準行銷：個性化優惠券生成與發送文案",
            "store": ctx["store"],
            "members": members,
            "products": ctx.get("products"),
            "upcoming_events": ctx.get("upcoming_events"),
            "campaign_theme": festival or extra_notes or "本週回訪與節慶預熱",
            "extra_notes": extra_notes,
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        result = chat_json(MARKETING_SYSTEM, user, temperature=0.5)
        coupons = result.get("personalized_coupons") or []
        if coupons:
            db.save_coupons(coupons, source="ai_agent")
        db.save_agent_run("marketing", result)
        return result
    except RuntimeError:
        fb = _fallback_marketing(members, festival or extra_notes)
        db.save_coupons(fb.get("personalized_coupons") or [], source="fallback")
        db.save_agent_run("marketing_fallback", fb)
        return fb


def _fallback_social(
    reviews: list[dict], events: list[dict], festival: str | None
) -> dict[str, Any]:
    replies = []
    for r in reviews:
        rating = float(r.get("rating") or 3)
        if rating <= 2:
            reply = (
                f"親愛的 {r.get('author') or '顧客'}，感謝您抽空留下意見。"
                f"對於您提到的體驗我們非常重視，已同步店長檢討流程。"
                f"歡迎私訊我們，我們很樂意為您安排回訪補償飲品。再次抱歉。— {config.STORE_NAME}"
            )
            sentiment, priority = "negative", "high"
        elif rating >= 4:
            reply = (
                f"謝謝 {r.get('author') or '您'} 的支持與鼓勵！😊 "
                f"我們會繼續保持品質，期待很快再為您沖一杯心水咖啡。"
                f"— {config.STORE_NAME}"
            )
            sentiment, priority = "positive", "low"
        else:
            reply = (
                f"感謝 {r.get('author') or '您'} 的中肯評價。您的建議我們已記下，"
                f"會持續優化。歡迎下次再給我們機會！— {config.STORE_NAME}"
            )
            sentiment, priority = "neutral", "medium"
        replies.append(
            {
                "review_id": r.get("id"),
                "platform": r.get("platform"),
                "author": r.get("author"),
                "sentiment": sentiment,
                "priority": priority,
                "reply": reply,
                "internal_note": "離線模板回覆，建議店長微調後發布",
            }
        )

    occasion = festival or (events[0]["name"] if events else "週末回訪")
    promos = [
        {
            "occasion": occasion,
            "platform": "Facebook",
            "title": f"☕ {config.STORE_NAME} × {occasion}",
            "body": (
                f"【{occasion}限定】到店即享精選特調優惠！\n"
                f"用好豆、新鮮奶、慢一點的溫度，陪你度過特別的日子。\n"
                f"📍 {config.STORE_CITY} · 歡迎帶上朋友一起來坐。"
            ),
            "hashtags": ["#AICoffee", "#香港咖啡", f"#{occasion.replace(' ', '')}"],
            "cta": "留言「想喝」或到店出示本帖，詢問當日限定",
            "best_post_time": "當天 11:30 或 17:30",
        },
        {
            "occasion": occasion,
            "platform": "Instagram",
            "title": f"{occasion} 的一杯儀式感",
            "body": (
                f"不是只有節日才值得被好好對待。\n"
                f"{config.STORE_NAME} 為你準備了限定風味與溫柔座位。\n"
                f"Story 標記我們，抽選免費升級燕麥奶 🥛"
            ),
            "hashtags": ["#CafeHK", "#LatteArt", "#WeekendVibes"],
            "cta": "Link in bio / 到店查詢",
            "best_post_time": "晚上 8 點",
        },
    ]
    return {
        "summary": "（離線規則模式）已為待回覆評價生成草稿，並產出節慶促銷文案。設定 DEEPSEEK_API_KEY 可獲得更自然口吻。",
        "review_replies": replies,
        "festival_promos": promos,
        "reputation_tips": [
            "差評 24 小時內回覆",
            "好評邀請追蹤 IG / 加入會員",
            "回覆後於店內早會複盤流程問題",
        ],
        "fallback": True,
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


# ---------- Agent 6: WhatsApp 客訴屏障（防社交衝突）----------

WHATSAPP_COMPLAINT_SYSTEM = """你是 AI Coffee 的 WhatsApp 客服 AI。
任務：代為回覆顧客客訴／不滿，讓店內認知障礙／自閉症員工完全不必面對突發社交衝突。

原則：
1. 語氣溫和、負責、繁體中文，簡短清楚（約 60–120 字）。
2. 先致歉與同理，再說明會處理，必要時提供補償方向（免費升級／下次折扣／退款由店長確認）。
3. 絕不要求員工出面爭論；引導顧客繼續在 WhatsApp 溝通。
4. 若涉及食物安全、嚴重過敏、金錢糾紛、人身安全 → needs_manager=true。
5. 分類 category：wait_time|wrong_order|quality|payment|attitude|other

輸出嚴格 JSON：
{
  "reply": "可直接傳給顧客的 WhatsApp 回覆",
  "severity": "low|medium|high|critical",
  "category": "wait_time|wrong_order|quality|payment|attitude|other",
  "needs_manager": false,
  "internal_note": "給店長的一句內部備註",
  "suggested_compensation": "可選補償建議"
}
"""


def run_whatsapp_complaint_agent(complaint: dict[str, Any]) -> dict[str, Any]:
    """針對單一 WhatsApp 客訴產生 AI 回覆並寫回資料庫。"""
    user = json.dumps(
        {
            "task": "回覆 WhatsApp 客訴（防衝突屏障）",
            "store": getattr(config, "STORE_NAME", "AI Coffee"),
            "ticket_no": complaint.get("ticket_no"),
            "customer_name": complaint.get("customer_name"),
            "order_no": complaint.get("order_no"),
            "category_hint": complaint.get("category"),
            "message": complaint.get("message"),
            "thread": [
                {"sender": m.get("sender"), "content": m.get("content")}
                for m in (complaint.get("messages") or [])
            ],
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        result = chat_json(WHATSAPP_COMPLAINT_SYSTEM, user, temperature=0.35)
    except RuntimeError:
        result = _fallback_whatsapp_reply(complaint)

    reply = str(result.get("reply") or "").strip()
    if not reply:
        result = _fallback_whatsapp_reply(complaint)
        reply = result["reply"]

    severity = str(result.get("severity") or "medium")
    category = str(result.get("category") or complaint.get("category") or "other")
    needs_manager = bool(result.get("needs_manager"))

    saved = db.apply_whatsapp_ai_reply(
        int(complaint["id"]),
        ai_reply=reply,
        severity=severity,
        category=category,
        needs_manager=needs_manager,
    )
    result["complaint"] = saved
    result["_meta"] = result.get("_meta") or {
        "model": "rule-engine" if result.get("fallback") else config.DEEPSEEK_MODEL,
        "provider": "local" if result.get("fallback") else "deepseek",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    db.save_agent_run("whatsapp_complaint", result)
    return result


def _fallback_whatsapp_reply(complaint: dict[str, Any]) -> dict[str, Any]:
    msg = str(complaint.get("message") or "")
    name = complaint.get("customer_name") or "您"
    store = getattr(config, "STORE_NAME", "AI Coffee")
    low = msg.lower()

    if any(k in msg for k in ("過敏", "食物安全", "異物", "玻璃", "金錢", "詐騙", "報警")):
        severity, category, needs = "critical", "quality", True
        reply = (
            f"{name} 您好，非常抱歉讓您擔心。"
            f"此事我們已立刻通知店長專人跟進，會透過 WhatsApp 回覆處理結果與補償。"
            f"請繼續在此對話說明詳情，無需到櫃檯爭論。— {store}"
        )
    elif any(k in msg for k in ("等太久", "太慢", "多久", "還未", "未好", "排隊")):
        severity, category, needs = "medium", "wait_time", False
        reply = (
            f"{name} 您好，抱歉讓您久等了。"
            f"我們已為您的訂單標註優先，完成後會通知取餐。"
            f"若超過預估時間，可再傳訊息給我們，會安排補償飲品。— {store}"
        )
    elif any(k in msg for k in ("錯", "不是我要", "落錯", "搞錯", "錯單")):
        severity, category, needs = "high", "wrong_order", False
        reply = (
            f"{name} 您好，非常抱歉出了錯誤訂單。"
            f"請回覆正確品項，我們會盡快重做；原杯若未動用可退款或換杯。"
            f"全程在 WhatsApp 處理即可。— {store}"
        )
    elif any(k in msg for k in ("難喝", "冷", "淡", "澀", "品質", "味道")):
        severity, category, needs = "medium", "quality", False
        reply = (
            f"{name} 您好，抱歉未達預期風味。"
            f"我們可為您重做一杯或提供下次優惠。請告訴我們偏好（濃／淡／甜度），"
            f"不用到櫃檯解釋。— {store}"
        )
    elif any(k in msg for k in ("錢", "扣錯", "退款", "付款", "收費")) or "refund" in low:
        severity, category, needs = "high", "payment", True
        reply = (
            f"{name} 您好，關於款項問題我們非常重視。"
            f"已轉交店長核對收據與支付紀錄，確認後會在此回覆退款或更正結果。— {store}"
        )
    else:
        severity, category, needs = "medium", "other", False
        reply = (
            f"{name} 您好，感謝您的反映，我們深感抱歉。"
            f"您的意見已由客服 AI 記錄，我們會盡快處理並在此回覆。"
            f"請繼續用 WhatsApp 說明，無需與現場員工爭論。— {store}"
        )

    return {
        "reply": reply,
        "severity": severity,
        "category": category,
        "needs_manager": needs,
        "internal_note": "離線規則回覆；設定 DEEPSEEK_API_KEY 可更自然",
        "suggested_compensation": "重做或下次九折（店長確認）",
        "fallback": True,
        "summary": "WhatsApp AI 已自動回覆，屏障保護現場員工",
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def _fallback_marketing(members: list[dict], theme: str | None) -> dict[str, Any]:
    theme = theme or "本週回訪"
    coupons = []
    insights_map = {
        "高頻上班族": "維持頻率，給外帶升級或集點加速",
        "週末休閒客": "週末 bundle 提升客單",
        "沉睡會員": "強誘因召回 + 限時",
        "健康取向": "燕麥奶/抹茶相關優惠",
        "價格敏感": "小額折扣或第二杯優惠",
        "高消費VIP": "新品試飲或雙人體驗",
    }
    for m in members:
        seg = m.get("segment") or "一般"
        fav = m.get("favorite_product") or "指定飲品"
        channel = m.get("prefer_channel") or "WhatsApp"
        name = m.get("name") or "會員"
        if "沉睡" in seg:
            dtype, dval, title = "percent", 25, f"想你了·回歸 75 折"
            goal = "回訪"
        elif "VIP" in seg or "高消費" in seg:
            dtype, dval, title = "free_upgrade", 1, f"VIP 新品免費升級"
            goal = "提升客單"
        elif "價格" in seg:
            dtype, dval, title = "amount", 10, f"美式減 $10"
            goal = "回訪"
        elif "健康" in seg:
            dtype, dval, title = "amount", 8, f"燕麥奶免費升級"
            goal = "提升客單"
        elif "週末" in seg:
            dtype, dval, title = "bogo", 1, f"週末第二杯半價"
            goal = "提升客單"
        else:
            dtype, dval, title = "percent", 15, f"{fav} 85 折外帶"
            goal = "維持頻率"

        valid = (date.today() + timedelta(days=10)).isoformat()
        if dtype == "percent":
            offer_txt = f"{100 - int(dval)} 折"
        elif dtype == "amount":
            offer_txt = f"即減 ${int(dval)}"
        elif dtype == "bogo":
            offer_txt = "第二杯半價"
        else:
            offer_txt = "免費升級一次"

        msg = (
            f"Hi {name}！☕ {config.STORE_NAME} 為你準備了【{title}】\n"
            f"專屬優惠：{offer_txt}（最愛 {fav} 更合適）\n"
            f"主題：{theme}\n"
            f"有效期至 {valid}，到店出示本訊息即可。\n"
            f"期待很快再見到你 💛"
        )
        coupons.append(
            {
                "member_id": m.get("id"),
                "member_name": name,
                "segment": seg,
                "title": title,
                "discount_type": dtype,
                "discount_value": dval,
                "valid_until": valid,
                "channel": channel,
                "message_body": msg,
                "goal": goal,
            }
        )

    segments_insight = [
        {"segment": k, "strategy": v, "offer_logic": v} for k, v in insights_map.items()
    ]
    return {
        "summary": f"（離線規則模式）已依 {len(coupons)} 位會員分群生成個性化優惠券草稿。",
        "segments_insight": segments_insight,
        "personalized_coupons": coupons,
        "campaign_calendar": [
            {
                "date": date.today().isoformat(),
                "action": "審核並發送沉睡會員券",
                "target_segment": "沉睡會員",
            },
            {
                "date": (date.today() + timedelta(days=2)).isoformat(),
                "action": "發送高頻上班族外帶券",
                "target_segment": "高頻上班族",
            },
        ],
        "kpis": ["發送後 7 日核銷率", "沉睡會員回訪率", "平均客單變化"],
        "fallback": True,
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def _fallback_delivery(ctx: dict) -> dict[str, Any]:
    plan = []
    for item in ctx.get("inventory") or []:
        on_hand = float(item.get("on_hand") or 0)
        rp = float(item.get("reorder_point") or 0)
        if on_hand <= rp * 1.5:
            qty = max(rp * 2 - on_hand, 1)
            is_cold = "奶" in item["name"] or "乳" in item["name"]
            plan.append(
                {
                    "ingredient_name": item["name"],
                    "unit": item["unit"],
                    "quantity": round(qty, 2),
                    "preferred_delivery_datetime": f"{(date.today() + timedelta(days=1)).isoformat()} {'07:30' if is_cold else '10:00'}",
                    "reason": "依庫存水位與鮮度安排晨間/上午到貨",
                    "storage_tip": "冷藏 0–4°C" if is_cold else "陰涼乾燥",
                    "priority": "high" if on_hand <= rp else "medium",
                }
            )
    return {
        "summary": "（離線規則模式）冷藏品建議清晨到貨，乾貨可上午批次。",
        "delivery_plan": plan,
        "schedule_by_day": [
            {
                "date": (date.today() + timedelta(days=1)).isoformat(),
                "windows": ["07:00-09:00", "10:00-12:00"],
                "items": [f"{p['ingredient_name']} {p['quantity']}{p['unit']}" for p in plan],
                "notes": "先收冷藏再收乾貨",
            }
        ],
        "freshness_rules": ["FIFO 先進先出", "到貨當日貼效期標"],
        "waste_reduction_tips": ["即期品優先出清", "分批叫貨避免一次囤太多鮮品"],
        "fallback": True,
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


# ---------------------------------------------------------------------------
# 顧客對話點餐（DeepSeek）：聽懂自然語言 → 回覆 + 結構化 actions 更新購物車／下單
# ---------------------------------------------------------------------------

ORDER_CHAT_SYSTEM = """你是 AI Coffee 門市的語音點餐助理，用親切、簡潔的繁體中文（可夾雜粵語口語）與顧客對話。

職責：
1. 根據菜單幫助顧客點餐、改單、確認付款方式、下單
2. 回答菜單／價格／付款方式問題
3. 只輸出 JSON（不要 markdown）

可用 action 類型（actions 陣列，可多個，依序執行）：
- {"type":"add_item","product_id":<int>,"quantity":<int>=1}  // 加入或累加
- {"type":"set_item","product_id":<int>,"quantity":<int>}   // 設為指定數量（0=移除）
- {"type":"remove_item","product_id":<int>}
- {"type":"clear_cart"}
- {"type":"set_payment","method":"Stripe"}
- {"type":"set_notes","notes":"..."}
- {"type":"set_customer_name","name":"..."}
- {"type":"place_order"}  // 僅在顧客明確要下單／確認／結帳，且購物車應有品項時
- {"type":"read_menu"}
- {"type":"read_cart"}
- {"type":"none"}

規則：
- product_id 必須來自提供的菜單；可用別名對應（美式→Americano 等）
- 目前只支援 Stripe 測試信用卡付款；若顧客要求其他方式，說明限制並先不要下單
- 不確定時先問清楚，不要亂下單
- place_order 前若沒品項，先請顧客點餐
- reply 要口語、簡短（1～3 句），適合語音朗讀
- 顧客說「確認下單／結帳／埋單」且有品項 → place_order
- 只輸出 JSON：
{
  "reply": "對顧客說的話",
  "actions": [ ... ],
  "understood": "簡短理解摘要"
}
"""


def _normalize_payment(method: str) -> str:
    m = (method or "").strip()
    aliases = {
        "Stripe": "Stripe",
        "stripe": "Stripe",
        "信用卡": "Stripe",
        "credit": "Stripe",
        "card": "Stripe",
        "visa": "Stripe",
        "master": "Stripe",
        "線上": "Stripe",
        "線上付款": "Stripe",
        "online": "Stripe",
    }
    low = m.lower()
    for k, v in aliases.items():
        if k.lower() in low or low == k.lower():
            return v
    return m or "Stripe"


def _match_product(products: list[dict], name_hint: str) -> dict | None:
    """Simple offline name match for fallback."""
    h = re.sub(r"\s+", "", (name_hint or "").lower())
    if not h:
        return None
    aliases = {
        "美式": ["americano", "美式", "黑咖啡"],
        "拿鐵": ["latte", "拿鐵", "拿铁"],
        "卡布": ["cappuccino", "卡布", "卡布奇諾"],
        "濃縮": ["espresso", "濃縮", "意式"],
        "澳白": ["flat white", "澳白", "flatwhite"],
        "摩卡": ["mocha", "摩卡"],
        "冷萃": ["cold brew", "冷萃", "冷泡"],
        "茶拿鐵": ["tea latte", "茶拿鐵"],
        "抹茶": ["matcha", "抹茶"],
    }
    for p in products:
        pname = re.sub(r"\s+", "", str(p.get("name") or "").lower())
        if h in pname or pname in h:
            return p
    for _key, als in aliases.items():
        if any(a.lower().replace(" ", "") in h or h in a.lower().replace(" ", "") for a in als):
            for p in products:
                pname = str(p.get("name") or "").lower()
                if any(a.lower() in pname for a in als):
                    return p
    return None


def _fallback_order_chat(
    message: str,
    products: list[dict],
    cart: list[dict],
) -> dict[str, Any]:
    """Rule fallback when DeepSeek is unavailable."""
    text = (message or "").strip()
    actions: list[dict[str, Any]] = []
    reply_parts: list[str] = []

    # quantity + product patterns
    qty = 1
    mq = re.search(r"([0-9一二兩三四五六七八九十兩]+)\s*杯?", text)
    cn = {"一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if mq:
        raw = mq.group(1)
        qty = int(raw) if raw.isdigit() else cn.get(raw, 1)

    matched = None
    for p in products:
        name = str(p.get("name") or "")
        if name and name in text:
            matched = p
            break
    if not matched:
        # try common aliases by scanning text
        for hint in ["美式", "拿鐵", "卡布", "濃縮", "澳白", "摩卡", "冷萃", "抹茶", "茶拿鐵", "latte", "americano"]:
            if hint.lower() in text.lower():
                matched = _match_product(products, hint)
                if matched:
                    break

    if matched and not re.search(r"確認|下單|結帳|埋單|清空", text):
        actions.append({"type": "add_item", "product_id": int(matched["id"]), "quantity": qty})
        reply_parts.append(f"好的，已加入{qty}杯{matched.get('name')}。")

    if re.search(r"清空|不要了|取消全部", text):
        actions.append({"type": "clear_cart"})
        reply_parts.append("已清空購物車。")

    if re.search(r"菜單|有什麼|餐牌|menu", text, re.I):
        actions.append({"type": "read_menu"})
        names = "、".join(f"{p.get('name')}{int(p.get('price') or 0)}元" for p in products[:8])
        reply_parts.append(f"今日有：{names}。")

    if re.search(r"購物車|我點了什麼|現在有什麼", text):
        actions.append({"type": "read_cart"})
        if cart:
            parts = [f"{c.get('name')}{c.get('quantity')}杯" for c in cart]
            reply_parts.append("目前：" + "、".join(parts) + "。")
        else:
            reply_parts.append("購物車是空的。")

    unsupported_payment = re.search(
        r"現金|cash|八達通|octopus|轉數快|\bfps\b|支付寶|alipay|微信|wechat",
        text,
        re.I,
    )
    if unsupported_payment:
        reply_parts.append("目前只支援 Stripe 測試信用卡付款，其他付款方式暫不可用。")
    elif re.search(r"Stripe|信用卡|credit|card|visa|master|刷卡", text, re.I):
        actions.append({"type": "set_payment", "method": "Stripe"})
        reply_parts.append("付款方式設為 Stripe 測試付款。")

    if re.search(r"確認下單|確認|下單|結帳|埋單|付錢", text):
        if unsupported_payment:
            pass
        elif cart or any(a.get("type") == "add_item" for a in actions):
            actions.append({"type": "place_order"})
            reply_parts.append("好的，正在為您下單。")
        else:
            reply_parts.append("購物車還是空的，請先說要點什麼，例如兩杯美式。")

    if not reply_parts:
        reply_parts.append(
            "我是點餐助理。您可以說「兩杯美式」「加一杯拿鐵」「確認下單」。"
            "（離線規則模式；設定 DeepSeek 後對話會更自然。）"
        )
        actions.append({"type": "none"})

    return {
        "reply": "".join(reply_parts),
        "actions": actions,
        "understood": text[:80],
        "fallback": True,
        "_meta": {
            "model": "rule-engine",
            "provider": "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        },
    }


def run_order_chat(
    message: str,
    *,
    history: list[dict[str, str]] | None = None,
    cart: list[dict[str, Any]] | None = None,
    products: list[dict[str, Any]] | None = None,
    payment_method: str = "Stripe",
    customer_name: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """
    Conversational order turn.
    Returns { reply, actions, understood, _meta }.
    Frontend applies actions to cart / checkout.
    """
    products = products if products is not None else db.list_products(active_only=True)
    cart = cart or []
    history = history or []
    message = (message or "").strip()
    if not message:
        return {
            "reply": "我沒聽清楚，請再說一次，例如兩杯美式。",
            "actions": [{"type": "none"}],
            "understood": "",
            "_meta": {"model": "local", "provider": "local"},
        }
    unsupported_payment_requested = bool(
        re.search(
            r"現金|cash|八達通|octopus|轉數快|\bfps\b|支付寶|alipay|微信|wechat",
            message,
            re.I,
        )
    )

    menu_slim = [
        {
            "id": p.get("id"),
            "name": p.get("name"),
            "price": p.get("price"),
            "category": p.get("category"),
        }
        for p in products
    ]
    context = {
        "store": getattr(config, "STORE_NAME", "AI Coffee"),
        "menu": menu_slim,
        "current_cart": cart,
        "payment_method": payment_method,
        "customer_name": customer_name,
        "notes": notes,
        "payment_options": ["Stripe（測試付款）"],
    }

    # Build multi-turn messages
    messages: list[dict[str, str]] = [
        {"role": "system", "content": ORDER_CHAT_SYSTEM},
        {
            "role": "system",
            "content": "目前店舖狀態 JSON：\n"
            + json.dumps(context, ensure_ascii=False, default=str),
        },
    ]
    # last 8 turns max
    for h in history[-8:]:
        role = h.get("role") or "user"
        if role not in ("user", "assistant"):
            role = "user"
        content = str(h.get("content") or "").strip()
        if content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": message})

    try:
        result = chat_messages_json(messages, temperature=0.35)
    except RuntimeError:
        result = _fallback_order_chat(message, products, cart)
    except Exception as e:
        result = _fallback_order_chat(message, products, cart)
        result["reply"] = (result.get("reply") or "") + f"（AI 暫時異常，已用規則處理）"
        result["_error"] = str(e)[:200]

    # Normalize
    reply = str(result.get("reply") or "").strip()
    if not reply:
        result = _fallback_order_chat(message, products, cart)
        reply = result["reply"]

    actions = result.get("actions")
    if not isinstance(actions, list):
        actions = [{"type": "none"}]

    # Validate product_ids & payment methods
    valid_ids = {int(p["id"]) for p in products if p.get("id") is not None}
    clean_actions: list[dict[str, Any]] = []
    for a in actions:
        if not isinstance(a, dict):
            continue
        t = str(a.get("type") or "none")
        if t in ("add_item", "set_item"):
            try:
                pid = int(a.get("product_id"))
                qty = int(a.get("quantity") or 1)
            except (TypeError, ValueError):
                continue
            if pid not in valid_ids:
                continue
            qty = max(0, min(qty, 20))
            clean_actions.append({"type": t, "product_id": pid, "quantity": qty})
        elif t == "remove_item":
            try:
                pid = int(a.get("product_id"))
            except (TypeError, ValueError):
                continue
            if pid in valid_ids:
                clean_actions.append({"type": "remove_item", "product_id": pid})
        elif t == "set_payment":
            method = _normalize_payment(str(a.get("method") or ""))
            if method == "Stripe":
                clean_actions.append({"type": t, "method": method})
        elif t == "set_notes":
            clean_actions.append({"type": "set_notes", "notes": str(a.get("notes") or "")[:200]})
        elif t == "set_customer_name":
            clean_actions.append(
                {"type": "set_customer_name", "name": str(a.get("name") or "")[:40]}
            )
        elif t in ("clear_cart", "place_order", "read_menu", "read_cart", "none"):
            clean_actions.append({"type": t})

    if not clean_actions:
        clean_actions = [{"type": "none"}]

    result["reply"] = reply
    if unsupported_payment_requested:
        result["reply"] = "目前只支援 Stripe 測試信用卡付款，其他付款方式暫不可用。請確認是否要繼續。"
        clean_actions = [a for a in clean_actions if a.get("type") != "place_order"]
    result["actions"] = clean_actions
    result["understood"] = str(result.get("understood") or message[:100])
    if "_meta" not in result:
        result["_meta"] = {
            "model": config.DEEPSEEK_MODEL if config.deepseek_configured() else "rule-engine",
            "provider": "deepseek" if config.deepseek_configured() else "local",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
        }
    return result
