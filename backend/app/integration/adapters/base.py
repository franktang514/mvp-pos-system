"""Machine adapter protocol."""

from __future__ import annotations

from typing import Protocol

from app.integration.schemas import StartJobCommand


class MachineAdapter(Protocol):
    async def start_job(self, cmd: StartJobCommand) -> None: ...

    async def cancel_job(self, job_id: str) -> None: ...
