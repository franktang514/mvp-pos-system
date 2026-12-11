"""
Vendor REST machine adapter skeleton (AIC-middleware-001).

Not fully wired for production: requires MW_VENDOR_BASE_URL + API key.
Dispatcher selects this when MW_MACHINE_ADAPTER=vendor_rest.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app import config
from app import domain as D
from app import domain_schema as ds
from app.integration.schemas import StartJobCommand

logger = logging.getLogger("ai_coffee.integration.vendor_rest")


class VendorRestAdapter:
    """
    POST {base}/jobs  to start; optional cancel endpoint.
    On transport failure → mark job error + re-raise for dispatcher hold logic.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_sec: float = 30.0,
    ):
        self.base_url = (base_url or config.MW_VENDOR_BASE_URL or "").rstrip("/")
        self.api_key = api_key if api_key is not None else config.MW_VENDOR_API_KEY
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _ensure_configured(self) -> None:
        if not self.base_url:
            raise RuntimeError(
                "MW_VENDOR_BASE_URL 未設定：無法使用 vendor_rest adapter"
            )

    async def start_job(self, cmd: StartJobCommand) -> None:
        self._ensure_configured()
        ds.update_job_status(cmd.job_id, D.JOB_STARTED)
        payload: dict[str, Any] = {
            "job_id": cmd.job_id,
            "recipe_id": cmd.recipe_id,
            "params": cmd.params,
            "idempotency_key": cmd.idempotency_key,
        }
        url = f"{self.base_url}/jobs"
        logger.info("VendorRest start_job %s → %s", cmd.job_id, url)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(url, json=payload, headers=self._headers())
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"vendor HTTP {resp.status_code}: {resp.text[:200]}"
                    )
        except Exception as e:
            logger.exception("VendorRest start_job failed job=%s", cmd.job_id)
            ds.update_job_status(cmd.job_id, D.JOB_ERROR, error_code=str(e)[:80])
            raise

    async def cancel_job(self, job_id: str) -> None:
        self._ensure_configured()
        url = f"{self.base_url}/jobs/{job_id}/cancel"
        logger.info("VendorRest cancel_job %s", job_id)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                await client.post(url, headers=self._headers())
            job = ds.get_machine_job(job_id)
            if job["status"] not in D.JOB_TERMINAL:
                ds.update_job_status(job_id, D.JOB_CANCELLED)
        except ValueError:
            pass
        except Exception:
            logger.exception("VendorRest cancel_job failed job=%s", job_id)
            raise
