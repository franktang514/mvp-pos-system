"""
AI Coffee 預測模型
參考 Colab: 營收/回本預估 + Monte Carlo 多情境模擬
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import numpy_financial as npf


@dataclass
class ForecastParams:
    """可調整的預測參數（店長可在 UI 修改）

    預設值對齊 Downloads/Ai coffee/Newcafe_budget draft_V1.xls：
    - 開業投資約 2,860,000
    - 食物飲品成本約營收 30%
    - 月固定開支（租金/水電/雜項等，不含全職薪金）+ 全職薪金
    - 日均收入 Y1 約 18k–30k → 杯數依單價回推
    """

    initial_investment: float = 2_860_000
    # 每日杯數範圍 (min, max) × 3 年（由 Budget Daily Income ÷ 均價回推）
    daily_cups_y1: tuple[float, float] = (500, 850)
    daily_cups_y2: tuple[float, float] = (850, 1050)
    daily_cups_y3: tuple[float, float] = (900, 1100)
    # 每月營業天數（Budget 以日收入 × 30 推月收入）
    days_per_month: int = 30
    # 每杯/每單平均價格：Y1 前4月、Y1 後8月、Y2、Y3
    price_y1_early: float = 32
    price_y1_late: float = 34
    price_y2: float = 35
    price_y3: float = 36
    # 變動成本（每杯 COGS）≈ 售價 30%
    cogs_per_cup: float = 10.5
    # 固定成本（不含全職薪金）× 3 年 + 全職薪金
    # Y1 營運支出約 471,233 − 薪金 233,000 = 238,233
    # Y2/Y3 營運支出約 483,900 − 薪金 233,000 = 250,900
    fixed_y1: float = 238_233
    fixed_y2: float = 250_900
    fixed_y3: float = 250_900
    staff_salary: float = 233_000
    # Monte Carlo
    n_simulations: int = 1000
    price_volatility: float = 0.05  # ±5%
    discount_rate_annual: float = 0.08
    seed: int | None = 123


def _price_schedule(p: ForecastParams) -> np.ndarray:
    return np.array(
        [p.price_y1_early] * 4
        + [p.price_y1_late] * 8
        + [p.price_y2] * 12
        + [p.price_y3] * 12,
        dtype=float,
    )


def _fixed_schedule(p: ForecastParams) -> np.ndarray:
    staff = p.staff_salary
    return np.array(
        [p.fixed_y1] * 12 + [p.fixed_y2] * 12 + [p.fixed_y3] * 12, dtype=float
    ) + staff


def run_base_forecast(p: ForecastParams | None = None, seed: int | None = None) -> dict[str, Any]:
    """基準情境：36 個月營收與回本預估。"""
    p = p or ForecastParams()
    rng = np.random.default_rng(seed if seed is not None else p.seed)

    daily_cups = np.concatenate(
        [
            np.round(rng.uniform(*p.daily_cups_y1, 12)).astype(int),
            np.round(rng.uniform(*p.daily_cups_y2, 12)).astype(int),
            np.round(rng.uniform(*p.daily_cups_y3, 12)).astype(int),
        ]
    )
    monthly_customers = daily_cups * p.days_per_month
    prices = _price_schedule(p)
    monthly_cogs = monthly_customers * p.cogs_per_cup
    monthly_fixed = _fixed_schedule(p)
    monthly_revenue = monthly_customers * prices
    monthly_profit = monthly_revenue - monthly_cogs - monthly_fixed
    cumulative_profit = np.cumsum(monthly_profit) - p.initial_investment

    positive = np.where(cumulative_profit > 0)[0]
    break_even_month: int | None = int(positive[0] + 1) if len(positive) else None

    months = list(range(1, 37))
    return {
        "months": months,
        "daily_cups": daily_cups.tolist(),
        "monthly_customers": monthly_customers.tolist(),
        "avg_price": prices.tolist(),
        "revenue": monthly_revenue.tolist(),
        "cogs": monthly_cogs.tolist(),
        "fixed_cost": monthly_fixed.tolist(),
        "monthly_profit": monthly_profit.tolist(),
        "cumulative_profit": cumulative_profit.tolist(),
        "break_even_month": break_even_month,
        "year1_profit": float(sum(monthly_profit[0:12])),
        "year2_profit": float(sum(monthly_profit[12:24])),
        "year3_profit": float(sum(monthly_profit[24:36])),
        "final_cumulative": float(cumulative_profit[-1]),
        "initial_investment": p.initial_investment,
    }


def _one_mc_run(p: ForecastParams, rng: np.random.Generator) -> dict[str, float]:
    daily_cups = np.concatenate(
        [
            rng.uniform(*p.daily_cups_y1, 12),
            rng.uniform(*p.daily_cups_y2, 12),
            rng.uniform(*p.daily_cups_y3, 12),
        ]
    )
    monthly_customers = daily_cups * p.days_per_month
    vol = p.price_volatility
    prices = _price_schedule(p) * rng.uniform(1 - vol, 1 + vol, 36)
    monthly_revenue = monthly_customers * prices
    monthly_cogs = monthly_customers * p.cogs_per_cup
    monthly_fixed = _fixed_schedule(p)
    monthly_profit = monthly_revenue - monthly_cogs - monthly_fixed
    cumulative = np.cumsum(monthly_profit) - p.initial_investment

    be = np.where(cumulative > 0)[0]
    be_month = float(be[0] + 1) if len(be) else 999.0

    cash_flows = np.concatenate(([-p.initial_investment], monthly_profit))
    roi = (cumulative[-1] / p.initial_investment) * 100
    monthly_rate = p.discount_rate_annual / 12
    try:
        npv_val = float(npf.npv(monthly_rate, cash_flows))
    except Exception:
        npv_val = float("nan")
    try:
        irr_val = float(npf.irr(cash_flows) * 100) if np.any(cash_flows > 0) else float("nan")
    except Exception:
        irr_val = float("nan")

    return {
        "final_profit": float(cumulative[-1]),
        "break_even": be_month,
        "ROI": float(roi),
        "NPV": npv_val,
        "IRR": irr_val,
    }


def run_monte_carlo(p: ForecastParams | None = None) -> dict[str, Any]:
    """Monte Carlo 多情境模擬。"""
    p = p or ForecastParams()
    rng = np.random.default_rng(p.seed)
    results = [_one_mc_run(p, rng) for _ in range(p.n_simulations)]

    final = np.array([r["final_profit"] for r in results])
    be = np.array([r["break_even"] for r in results])
    roi = np.array([r["ROI"] for r in results])
    npv = np.array([r["NPV"] for r in results], dtype=float)
    irr = np.array([r["IRR"] for r in results], dtype=float)

    def safe_mean(arr: np.ndarray) -> float:
        clean = arr[np.isfinite(arr)]
        return float(np.mean(clean)) if len(clean) else float("nan")

    return {
        "n_simulations": p.n_simulations,
        "initial_investment": p.initial_investment,
        "final_profit_mean": float(np.mean(final)),
        "final_profit_median": float(np.median(final)),
        "final_profit_p10": float(np.percentile(final, 10)),
        "final_profit_p90": float(np.percentile(final, 90)),
        "break_even_mean": float(np.mean(be[be < 999])) if np.any(be < 999) else None,
        "roi_mean": float(np.mean(roi)),
        "npv_mean": safe_mean(npv),
        "irr_mean": safe_mean(irr),
        "prob_break_even_3y": float(np.mean(be <= 36) * 100),
        "prob_profit_3y": float(np.mean(final > 0) * 100),
        "histogram_bins": np.histogram(final / 10000, bins=20)[0].tolist(),
        "histogram_edges": np.histogram(final / 10000, bins=20)[1].tolist(),
    }


def forecast_from_history(
    daily_records: list[dict[str, Any]],
    months_ahead: int = 6,
    avg_price_fallback: float = 35.0,
    cogs_per_cup: float = 10.5,
    monthly_fixed: float = 471_233,
    days_per_month: int = 30,
) -> dict[str, Any]:
    """
    依歷史每日數據預測未來 N 個月。
    使用簡單趨勢：近 30 日平均杯數 + 線性斜率外推。

    無歷史時回退參數對齊 Budget plan（COGS 30%、月固定開支約 47 萬）。
    """
    if not daily_records:
        # 無歷史：以 Budget Y1 首月日收入 / 均價作中位估計
        base_cups = 18000.0 / max(avg_price_fallback, 1.0)
        trend = 0.0
        avg_price = avg_price_fallback
    else:
        cups = np.array([r["cups"] for r in daily_records], dtype=float)
        revenues = np.array([r["revenue"] for r in daily_records], dtype=float)
        prices = np.array(
            [
                (r["revenue"] / r["cups"]) if r["cups"] > 0 else avg_price_fallback
                for r in daily_records
            ],
            dtype=float,
        )
        avg_price = float(np.mean(prices[-30:])) if len(prices) else avg_price_fallback
        # 用近 30 天（或全部）做趨勢
        window = cups[-min(30, len(cups)) :]
        base_cups = float(np.mean(window))
        if len(window) >= 7:
            x = np.arange(len(window))
            trend = float(np.polyfit(x, window, 1)[0])  # 每日斜率
        else:
            trend = 0.0

    months = list(range(1, months_ahead + 1))
    forecasts = []
    for m in months:
        # 每月中點約 +15 天的趨勢
        predicted_daily = max(10.0, base_cups + trend * (m * 15))
        customers = predicted_daily * days_per_month
        revenue = customers * avg_price
        cogs = customers * cogs_per_cup
        profit = revenue - cogs - monthly_fixed
        forecasts.append(
            {
                "month_offset": m,
                "predicted_daily_cups": round(predicted_daily, 1),
                "predicted_customers": round(customers, 0),
                "predicted_avg_price": round(avg_price, 2),
                "predicted_revenue": round(revenue, 0),
                "predicted_cogs": round(cogs, 0),
                "predicted_fixed": monthly_fixed,
                "predicted_profit": round(profit, 0),
            }
        )

    return {
        "base_daily_cups": round(base_cups, 1),
        "daily_trend": round(trend, 3),
        "avg_price_used": round(avg_price, 2),
        "months_ahead": months_ahead,
        "forecasts": forecasts,
    }


def params_from_dict(data: dict[str, Any]) -> ForecastParams:
    """從 API JSON 建 ForecastParams。"""
    p = ForecastParams()
    mapping = {
        "initial_investment": float,
        "days_per_month": int,
        "price_y1_early": float,
        "price_y1_late": float,
        "price_y2": float,
        "price_y3": float,
        "cogs_per_cup": float,
        "fixed_y1": float,
        "fixed_y2": float,
        "fixed_y3": float,
        "staff_salary": float,
        "n_simulations": int,
        "price_volatility": float,
        "discount_rate_annual": float,
    }
    for key, cast in mapping.items():
        if key in data and data[key] is not None:
            setattr(p, key, cast(data[key]))

    for year_key, attr in [
        ("daily_cups_y1", "daily_cups_y1"),
        ("daily_cups_y2", "daily_cups_y2"),
        ("daily_cups_y3", "daily_cups_y3"),
    ]:
        if year_key in data and data[year_key] is not None:
            v = data[year_key]
            if isinstance(v, (list, tuple)) and len(v) == 2:
                setattr(p, attr, (float(v[0]), float(v[1])))

    if "seed" in data:
        p.seed = data["seed"]
    return p


def default_params_dict() -> dict[str, Any]:
    p = ForecastParams()
    d = asdict(p)
    return d
