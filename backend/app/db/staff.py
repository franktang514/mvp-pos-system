"""Staff traffic-light queue domain."""

from app.database import (
    LIGHT_RED_WAIT_SEC,
    LIGHT_YELLOW_SLOTS,
    MACHINE_BUTTON_MAP,
    build_traffic_light_queue,
    complete_staff_cup,
    machine_for_product,
)

__all__ = [
    "MACHINE_BUTTON_MAP",
    "LIGHT_RED_WAIT_SEC",
    "LIGHT_YELLOW_SLOTS",
    "machine_for_product",
    "build_traffic_light_queue",
    "complete_staff_cup",
]
