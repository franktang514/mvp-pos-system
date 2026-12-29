"""DeepSeek AI agent endpoints."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app import config
from app import database as db
from app import ai_agent

router = APIRouter(tags=["ai"])

class AgentRunIn(BaseModel):
    weather: Optional[str] = None
    horizon_days: int = Field(7, ge=1, le=14)
    extra_notes: str = ""
    festival: Optional[str] = None

@router.get("/api/ai/status")
def api_ai_status():
    return {
        "configured": config.deepseek_configured(),
        "provider": "deepseek",
        "model": config.DEEPSEEK_MODEL,
        "base_url": config.DEEPSEEK_BASE_URL,
        "store_name": config.STORE_NAME,
        "store_city": config.STORE_CITY,
        "mode": "deepseek" if config.deepseek_configured() else "rule-engine-fallback",
        "hint": None if config.deepseek_configured() else "請在專案根目錄 .env 設定 DEEPSEEK_API_KEY 後重啟 ./be",
    }

@router.post("/api/ai/forecast")
def api_ai_forecast(body: AgentRunIn | None = None):
    b = body or AgentRunIn()
    try:
        return ai_agent.run_sales_forecast_agent(weather=b.weather, horizon_days=b.horizon_days, extra_notes=b.extra_notes)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@router.post("/api/ai/procurement")
def api_ai_procurement(body: AgentRunIn | None = None):
    b = body or AgentRunIn()
    try:
        return ai_agent.run_procurement_agent(weather=b.weather, horizon_days=b.horizon_days, extra_notes=b.extra_notes)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@router.post("/api/ai/delivery")
def api_ai_delivery(body: AgentRunIn | None = None):
    b = body or AgentRunIn()
    try:
        return ai_agent.run_delivery_agent(weather=b.weather, horizon_days=b.horizon_days, extra_notes=b.extra_notes)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@router.post("/api/ai/social")
def api_ai_social(body: AgentRunIn | None = None):
    b = body or AgentRunIn()
    try:
        return ai_agent.run_social_agent(weather=b.weather, horizon_days=b.horizon_days, extra_notes=b.extra_notes, festival=b.festival)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@router.post("/api/ai/marketing")
def api_ai_marketing(body: AgentRunIn | None = None):
    b = body or AgentRunIn()
    try:
        return ai_agent.run_marketing_agent(weather=b.weather, horizon_days=b.horizon_days, extra_notes=b.extra_notes, festival=b.festival)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

@router.post("/api/ai/performance-summary")
def api_ai_performance_summary():
    try:
        report = db.daily_analytics()
        return ai_agent.run_business_performance_summary(report)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

@router.get("/api/ai/runs")
def api_ai_runs(limit: int = 10):
    return {"runs": db.list_agent_runs(limit=limit)}

