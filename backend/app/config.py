"""從專案根目錄 .env 讀取設定。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env")


def env(key: str, default: str = "") -> str:
    return (os.getenv(key) or default).strip()


DEEPSEEK_API_KEY = env("DEEPSEEK_API_KEY")
DEEPSEEK_BASE_URL = env("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = env("DEEPSEEK_MODEL", "deepseek-chat")
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY")
STRIPE_CURRENCY = env("STRIPE_CURRENCY", "hkd").lower()
STRIPE_SUCCESS_URL = env(
    "STRIPE_SUCCESS_URL",
    "http://127.0.0.1:3000/customer.html?stripe=success&session_id={CHECKOUT_SESSION_ID}",
)
STRIPE_CANCEL_URL = env(
    "STRIPE_CANCEL_URL",
    "http://127.0.0.1:3000/customer.html?stripe=cancelled",
)
STORE_CITY = env("STORE_CITY", "Hong Kong")
STORE_NAME = env("STORE_NAME", "AI Coffee")
STORE_ID = env("STORE_ID", "STORE-HK-001")

# ----- Middleware (AIC-middleware-001) -----
MW_MODE = env("MW_MODE", "inprocess")  # inprocess | edge | remote
MW_MACHINE_ADAPTER = env("MW_MACHINE_ADAPTER", "mock")  # mock | vendor_rest | edge
MW_VENDOR_BASE_URL = env("MW_VENDOR_BASE_URL", "")
MW_VENDOR_API_KEY = env("MW_VENDOR_API_KEY", "")
MW_MAX_RETRIES = int(env("MW_MAX_RETRIES", "3") or "3")
MW_JOB_TIMEOUT_SEC = int(env("MW_JOB_TIMEOUT_SEC", "300") or "300")
MW_CALLBACK_TIMEOUT_SEC = int(env("MW_CALLBACK_TIMEOUT_SEC", "5") or "5")
MW_ALLOW_PARALLEL = env("MW_ALLOW_PARALLEL", "false").lower() in ("1", "true", "yes")
MW_MAX_INFLIGHT = int(env("MW_MAX_INFLIGHT", "1") or "1")
MW_FREEZE_AFTER_ERRORS = int(env("MW_FREEZE_AFTER_ERRORS", "3") or "3")
MW_CALLBACK_HOST_ALLOWLIST = env("MW_CALLBACK_HOST_ALLOWLIST", "localhost,127.0.0.1")
MW_AUTO_CLOSE_ORDER_ON_COMPLETED = env("MW_AUTO_CLOSE_ORDER_ON_COMPLETED", "false").lower() in (
    "1",
    "true",
    "yes",
)
MW_WEBHOOK_SECRET = env("MW_WEBHOOK_SECRET", "")
try:
    MW_MOCK_DELAY_SEC = float(env("MW_MOCK_DELAY_SEC", "0.05") or "0.05")
except ValueError:
    MW_MOCK_DELAY_SEC = 0.05

# ----- Orchestration (AIC-ORCH-001) -----
ORCH_WORKFLOW_KEY = env("ORCH_WORKFLOW_KEY", "brew_v1")
ORCH_ENABLE_AI_PRIORITIZER = env("ORCH_ENABLE_AI_PRIORITIZER", "false").lower() in (
    "1",
    "true",
    "yes",
)
ORCH_REQUIRE_PICKUP_CONFIRM = env("ORCH_REQUIRE_PICKUP_CONFIRM", "true").lower() in (
    "1",
    "true",
    "yes",
)
ORCH_JOB_TIMEOUT_SEC = int(env("ORCH_JOB_TIMEOUT_SEC", "300") or "300")
ORCH_SPLIT_QTY = env("ORCH_SPLIT_QTY", "true").lower() in ("1", "true", "yes")
ORCH_ON_MACHINE_ERROR = env("ORCH_ON_MACHINE_ERROR", "hold")  # hold | manual | cancel
ORCH_AUTO_DISPATCH_ON_PAY = env("ORCH_AUTO_DISPATCH_ON_PAY", "true").lower() in (
    "1",
    "true",
    "yes",
)
ORCH_AI_TIMEOUT_MS = int(env("ORCH_AI_TIMEOUT_MS", "800") or "800")
ORCH_ENQUEUE_MAX_RETRY = int(env("ORCH_ENQUEUE_MAX_RETRY", "2") or "2")


def deepseek_configured() -> bool:
    return bool(DEEPSEEK_API_KEY) and not DEEPSEEK_API_KEY.startswith("sk-your-")


def stripe_configured() -> bool:
    return STRIPE_SECRET_KEY.startswith("sk_test_")
