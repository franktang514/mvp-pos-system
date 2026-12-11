"""Mock machine adapter — MVP without real hardware."""

from __future__ import annotations

import asyncio
import logging

from app.integration.schemas import StartJobCommand
from app import domain as D
from app import domain_schema as ds

logger = logging.getLogger("ai_coffee.integration.mock")


class MockMachineAdapter:
    """Simulates brew: started → in_progress → completed."""

    def __init__(self, delay_sec: float = 0.05, auto_complete: bool = True):
        self.delay_sec = delay_sec
        self.auto_complete = auto_complete

    async def start_job(self, cmd: StartJobCommand) -> None:
        logger.info("Mock start_job %s recipe=%s", cmd.job_id, cmd.recipe_id)
        ds.update_job_status(cmd.job_id, D.JOB_STARTED)
        if self.auto_complete:
            await asyncio.sleep(self.delay_sec)
            ds.update_job_status(cmd.job_id, D.JOB_IN_PROGRESS)
            await asyncio.sleep(self.delay_sec)
            ds.update_job_status(cmd.job_id, D.JOB_COMPLETED)

    async def cancel_job(self, job_id: str) -> None:
        logger.info("Mock cancel_job %s", job_id)
        try:
            job = ds.get_machine_job(job_id)
            if job["status"] not in D.JOB_TERMINAL:
                ds.update_job_status(job_id, D.JOB_CANCELLED)
        except ValueError:
            pass
