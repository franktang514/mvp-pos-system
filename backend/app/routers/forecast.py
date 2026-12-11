"""Financial forecast / Monte Carlo."""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel, Field
from app import database as db
from app.prediction import default_params_dict, forecast_from_history, params_from_dict, run_base_forecast, run_monte_carlo

router = APIRouter(tags=["forecast"])

class ForecastParamsIn(BaseModel):
    initial_investment: Optional[float] = None
    days_per_month: Optional[int] = None
    price_y1_early: Optional[float] = None
    price_y1_late: Optional[float] = None
    price_y2: Optional[float] = None
    price_y3: Optional[float] = None
    cogs_per_cup: Optional[float] = None
    fixed_y1: Optional[float] = None
    fixed_y2: Optional[float] = None
    fixed_y3: Optional[float] = None
    staff_salary: Optional[float] = None
    n_simulations: Optional[int] = None
    price_volatility: Optional[float] = None
    discount_rate_annual: Optional[float] = None
    daily_cups_y1: Optional[list[float]] = None
    daily_cups_y2: Optional[list[float]] = None
    daily_cups_y3: Optional[list[float]] = None
    seed: Optional[int] = None

class HistoryForecastIn(BaseModel):
    months_ahead: int = Field(6, ge=1, le=36)
    avg_price_fallback: float = 25.0
    cogs_per_cup: float = 6.0
    monthly_fixed: float = 65_000
    days_per_month: int = 24

@router.get("/api/params/default")
def api_default_params():
    return default_params_dict()

@router.post("/api/forecast/base")
def api_base_forecast(body: ForecastParamsIn | None = None):
    data = body.model_dump(exclude_none=True) if body else {}
    return run_base_forecast(params_from_dict(data))

@router.post("/api/forecast/monte-carlo")
def api_monte_carlo(body: ForecastParamsIn | None = None):
    data = body.model_dump(exclude_none=True) if body else {}
    p = params_from_dict(data)
    if p.n_simulations > 5000:
        p.n_simulations = 5000
    return run_monte_carlo(p)

@router.post("/api/forecast/from-history")
def api_history_forecast(body: HistoryForecastIn):
    records = list(reversed(db.list_records(limit=90)))
    return forecast_from_history(
        daily_records=records,
        months_ahead=body.months_ahead,
        avg_price_fallback=body.avg_price_fallback,
        cogs_per_cup=body.cogs_per_cup,
        monthly_fixed=body.monthly_fixed,
        days_per_month=body.days_per_month,
    )

