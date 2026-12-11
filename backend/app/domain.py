"""
Domain constants — aligned with AIC-ARCH-001 / AIC-middleware-001 / AIC-ORCH-001.

Use these names in new POS / integration / orchestration code.
Legacy customer_orders.status values are mapped for backward compatibility.
"""

from __future__ import annotations

# ----- Store / channel -----
DEFAULT_STORE_ID = "STORE-HK-001"

CHANNEL_QR_WEB = "qr_web"
CHANNEL_STAFF_POS = "staff_pos"
CHANNEL_MANAGER = "manager"

# ----- Order status (ARCH logical model) -----
ORDER_RECEIVED = "received"
ORDER_PAID = "paid"
ORDER_QUEUED = "queued"
ORDER_BREWING = "brewing"
ORDER_READY = "ready"
ORDER_COMPLETED = "completed"
ORDER_CANCELLED = "cancelled"
ORDER_ERROR = "error"

# Legacy UI statuses still used by frontend
LEGACY_PENDING_PAYMENT = "pending_payment"
LEGACY_PREPARING = "preparing"  # maps conceptually to brewing

# ----- Line item status -----
LINE_PENDING = "pending"
LINE_BREWING = "brewing"
LINE_DONE = "done"
LINE_ERROR = "error"
LINE_CANCELLED = "cancelled"

# ----- Machine job status (Middleware) -----
JOB_QUEUED = "queued"
JOB_STARTED = "started"
JOB_IN_PROGRESS = "in_progress"
JOB_COMPLETED = "completed"
JOB_ERROR = "error"
JOB_CANCELLED = "cancelled"

JOB_TERMINAL = frozenset({JOB_COMPLETED, JOB_ERROR, JOB_CANCELLED})

# Legal job transitions (AIC-MW-001). Same-status is a no-op.
JOB_TRANSITIONS: dict[str, frozenset[str]] = {
    JOB_QUEUED: frozenset({JOB_STARTED, JOB_ERROR, JOB_CANCELLED}),
    JOB_STARTED: frozenset({JOB_IN_PROGRESS, JOB_COMPLETED, JOB_ERROR, JOB_CANCELLED}),
    JOB_IN_PROGRESS: frozenset({JOB_COMPLETED, JOB_ERROR, JOB_CANCELLED}),
    JOB_COMPLETED: frozenset(),
    JOB_ERROR: frozenset(),
    JOB_CANCELLED: frozenset(),
}

# Middleware error codes (stable; shown as human text by POS)
MW_SCHEMA_INVALID = "MW_SCHEMA_INVALID"
MW_RECIPE_UNKNOWN = "MW_RECIPE_UNKNOWN"
MW_MACHINE_BUSY = "MW_MACHINE_BUSY"
MW_MACHINE_TIMEOUT = "MW_MACHINE_TIMEOUT"
MW_MACHINE_FAULT = "MW_MACHINE_FAULT"
MW_ADAPTER_UNAVAILABLE = "MW_ADAPTER_UNAVAILABLE"
MW_CALLBACK_FAILED = "MW_CALLBACK_FAILED"
MW_CANCELLED_BY_STAFF = "MW_CANCELLED_BY_STAFF"
MW_QUEUE_FROZEN = "MW_QUEUE_FROZEN"
MW_ILLEGAL_TRANSITION = "MW_ILLEGAL_TRANSITION"

MANUAL_RECIPE_SENTINELS = frozenset({"", "MANUAL", "NONE", "RCP-MANUAL"})

# ----- Task card -----
CARD_BREW = "brew"
CARD_HANDOFF = "handoff"
CARD_RESTOCK = "restock"
CARD_ALERT = "alert"
CARD_SUPPORT = "support"

COLOR_RED = "red"
COLOR_YELLOW = "yellow"
COLOR_GREEN = "green"

CARD_OPEN = "open"
CARD_DOING = "doing"
CARD_DONE = "done"
CARD_CANCELLED = "cancelled"

# ----- Workflow run -----
WF_BREW_V1 = "brew_v1"
WF_MANUAL_BREW_V1 = "manual_brew_v1"

RUN_RUNNING = "running"
RUN_WAITING = "waiting"
RUN_SUCCEEDED = "succeeded"
RUN_FAILED = "failed"
RUN_CANCELLED = "cancelled"

# Node ids (ORCH brew_v1)
NODE_VALIDATE = "ValidateOrder"
NODE_EXPAND = "ExpandLineItems"
NODE_PLAN = "PlanTasksAndJobs"
NODE_ENQUEUE = "EnqueueMachineJobs"
NODE_AWAIT_PROD = "AwaitProduction"
NODE_STAFF_HANDOFF = "StaffHandoff"
NODE_AWAIT_PICKUP = "AwaitPickupConfirm"
NODE_COMPLETE = "CompleteOrderLine"
NODE_MANUAL_BREW = "ManualBrew"
NODE_STAFF_INTERVENE = "StaffIntervene"
NODE_END = "END"

# ----- Event types (event_log) -----
EVT_ORDER_CREATED = "order.created"
EVT_ORDER_PAID = "order.paid"
EVT_ORDER_CONFIRMED = "order.confirmed"
EVT_JOB_ENQUEUED = "job.enqueued"
EVT_JOB_STARTED = "job.started"
EVT_JOB_COMPLETED = "job.completed"
EVT_JOB_ERROR = "job.error"
EVT_TASK_CREATED = "task.created"
EVT_TASK_COMPLETED = "task.completed"
EVT_WF_TRANSITION = "workflow.transition"
EVT_QUEUE_HOLD = "queue.hold"
EVT_QUEUE_RESUME = "queue.resume"

# Recipe map: product name -> recipe_id (ARCH)
PRODUCT_RECIPE_MAP: dict[str, str] = {
    "Americano": "RCP-AMERICANO",
    "Latte": "RCP-LATTE-HOT",
    "Cappuccino": "RCP-CAPPUCCINO",
    "Espresso": "RCP-ESPRESSO",
    "Flat White": "RCP-FLAT-WHITE",
    "Mocha": "RCP-MOCHA",
    "Cold Brew": "RCP-COLD-BREW",
    "Tea Latte": "RCP-TEA-LATTE",
    "Matcha Latte": "RCP-MATCHA-LATTE",
}


def recipe_for_product(name: str) -> str:
    return PRODUCT_RECIPE_MAP.get(name.strip(), f"RCP-{name.upper().replace(' ', '-')}")


def is_machine_recipe(recipe_id: str | None) -> bool:
    """False → ManualBrew; do not enqueue Middleware."""
    if recipe_id is None:
        return False
    rid = str(recipe_id).strip()
    if rid in MANUAL_RECIPE_SENTINELS:
        return False
    return True


def can_transition_job(current: str, nxt: str) -> bool:
    if current == nxt:
        return True
    return nxt in JOB_TRANSITIONS.get(current, frozenset())


def map_legacy_order_status(status: str) -> str:
    """Map legacy UI status to ARCH order status for APIs."""
    if status == LEGACY_PREPARING:
        return ORDER_BREWING
    if status == LEGACY_PENDING_PAYMENT:
        return ORDER_RECEIVED
    return status
