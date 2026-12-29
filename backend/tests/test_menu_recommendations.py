from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import ai_agent
from app.routers import customer


PRODUCTS = [
    {"id": 1, "name": "Americano", "price": 28, "category": "Coffee", "sort_order": 1},
    {"id": 2, "name": "Latte", "price": 34, "category": "Coffee", "sort_order": 2},
    {"id": 3, "name": "Matcha Latte", "price": 36, "category": "Tea", "sort_order": 3},
    {"id": 4, "name": "Mocha", "price": 38, "category": "Coffee", "sort_order": 4},
    {"id": 5, "name": "Cold Brew", "price": 32, "category": "Coffee", "sort_order": 5},
]


def test_deepseek_recommendations_only_return_available_products(monkeypatch):
    monkeypatch.setattr(
        ai_agent,
        "chat_json",
        lambda *_args, **_kwargs: {
            "title": "為你推薦",
            "summary": "搭配看看",
            "recommendations": [
                {"product_id": 1, "reason": "已在購物車"},
                {"product_id": 2, "reason": "香濃奶咖", "suggested_quantity": 8},
                {"product_id": 999, "reason": "不存在的商品"},
                {"product_id": 3, "reason": "茶香平衡"},
                {"product_id": 4, "reason": "可可風味"},
                {"product_id": 5, "reason": "超出推薦數量"},
            ],
        },
    )

    result = ai_agent.run_menu_recommendations(
        cart=[{"product_id": 1, "quantity": 1}],
        preferences="少糖",
        products=PRODUCTS,
    )

    assert result["fallback"] is False
    assert [item["product_id"] for item in result["recommendations"]] == [2, 3, 4]
    assert result["recommendations"][0]["price"] == 34
    assert result["recommendations"][0]["suggested_quantity"] == 3


def test_recommendations_fall_back_when_deepseek_is_unavailable(monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise RuntimeError("API unavailable")

    monkeypatch.setattr(ai_agent, "chat_json", unavailable)

    result = ai_agent.run_menu_recommendations(
        cart=[{"product_id": 1, "quantity": 1}],
        products=PRODUCTS,
    )

    assert result["fallback"] is True
    assert result["recommendations"]
    assert 1 not in [item["product_id"] for item in result["recommendations"]]


def test_customer_recommendation_endpoint_uses_catalog_and_cart(monkeypatch):
    monkeypatch.setattr(customer.db, "list_products", lambda active_only: PRODUCTS)
    monkeypatch.setattr(
        ai_agent,
        "chat_json",
        lambda *_args, **_kwargs: {
            "recommendations": [{"product_id": 1}, {"product_id": 2, "reason": "香濃奶咖"}]
        },
    )
    app = FastAPI()
    app.include_router(customer.router)

    response = TestClient(app).post(
        "/api/customer/menu-recommendations",
        json={"cart": [{"product_id": 1, "quantity": 1}], "preferences": "少糖"},
    )

    assert response.status_code == 200
    result = response.json()
    assert [item["product_id"] for item in result["recommendations"]] == [2]
    assert result["recommendations"][0]["name"] == "Latte"
