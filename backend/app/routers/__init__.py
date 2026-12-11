"""HTTP route modules — included by app.main."""
from app.routers import (
    ai,
    crm,
    customer,
    forecast,
    health,
    inventory,
    orchestration_mw,
    payments,
    products,
    receipts,
    records,
    staff,
    whatsapp,
)

ALL_ROUTERS = [
    health.router,
    products.router,
    receipts.router,
    records.router,
    inventory.router,
    ai.router,
    crm.router,
    forecast.router,
    orchestration_mw.router,
    payments.router,
    customer.router,
    staff.router,
    whatsapp.router,
]
