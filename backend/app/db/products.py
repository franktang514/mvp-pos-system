"""Products + product sales domain."""

from app.database import (
    create_product,
    delete_product,
    get_product,
    get_sales_for_date,
    list_products,
    product_stats,
    save_daily_with_products,
    update_product,
)

__all__ = [
    "list_products",
    "get_product",
    "create_product",
    "update_product",
    "delete_product",
    "product_stats",
    "get_sales_for_date",
    "save_daily_with_products",
]
