"""Schema bootstrap + seed entrypoints."""

from app.database import (
    init_db,
    seed_crm_if_empty,
    seed_inventory_if_empty,
    seed_products_if_empty,
    seed_sample_if_empty,
)

__all__ = [
    "init_db",
    "seed_sample_if_empty",
    "seed_products_if_empty",
    "seed_inventory_if_empty",
    "seed_crm_if_empty",
]
