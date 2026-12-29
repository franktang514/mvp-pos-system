from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import ai_agent
from app.routers import ai


REPORT = {
    "date": "2026-12-15",
    "source": "receipts",
    "summary": {
        "revenue": 100,
        "cups": 4,
        "paid_count": 2,
        "gross_profit": 70,
        "avg_ticket": 50,
    },
    "popular_items": [{"name": "Latte", "qty": 3, "revenue": 75}],
    "top_by_qty": {"name": "Latte", "qty": 3},
    "peak_hour": {"label": "10:00", "receipt_count": 1},
    "insights": ["Latte is today's top item"],
    "week_trend": [],
}


def test_performance_summary_uses_deepseek_and_keeps_pos_metrics(monkeypatch):
    monkeypatch.setattr(ai.db, "daily_analytics", lambda: REPORT)
    monkeypatch.setattr(
        ai_agent,
        "chat_json",
        lambda *_args, **_kwargs: {
            "summary": "今日表現穩定。",
            "highlights": ["Latte 銷量領先。"],
            "actions": ["尖峰前檢查備料。"],
        },
    )
    app = FastAPI()
    app.include_router(ai.router)

    response = TestClient(app).post("/api/ai/performance-summary")

    assert response.status_code == 200
    result = response.json()
    assert result["date"] == REPORT["date"]
    assert result["metrics"] == {
        "revenue": 100,
        "cups": 4,
        "receipts": 2,
        "gross_profit": 70,
    }
    assert result["fallback"] is False
    assert result["summary"] == "今日表現穩定。"


def test_performance_summary_uses_local_fallback_when_ai_is_unavailable(monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("API unavailable")

    monkeypatch.setattr(ai_agent, "chat_json", unavailable)

    result = ai_agent.run_business_performance_summary(REPORT)

    assert result["fallback"] is True
    assert "HK$100" in result["summary"]
    assert result["highlights"]
    assert result["actions"]
