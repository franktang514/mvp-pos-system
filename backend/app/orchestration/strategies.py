"""Prioritizer strategies — FIFO default; optional AI flag (fallback FIFO)."""

from __future__ import annotations

from typing import Any, Protocol

from app import config


class Prioritizer(Protocol):
    def prioritize(self, units: list[dict[str, Any]]) -> list[dict[str, Any]]: ...


class FifoPrioritizer:
    def prioritize(self, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(
            units,
            key=lambda u: (int(u.get("priority", 100)), str(u.get("created_at", ""))),
        )


class OptionalAIPrioritizer:
    """Only ranks when ORCH_ENABLE_AI_PRIORITIZER; never blocks on failure."""

    def prioritize(self, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not config.ORCH_ENABLE_AI_PRIORITIZER:
            return FifoPrioritizer().prioritize(units)
        try:
            # Placeholder: future LLM/heuristic ranker
            # Keep FIFO until a real model is wired (Zero-AI safe).
            return FifoPrioritizer().prioritize(units)
        except Exception:
            return FifoPrioritizer().prioritize(units)


def get_prioritizer() -> Prioritizer:
    if config.ORCH_ENABLE_AI_PRIORITIZER:
        return OptionalAIPrioritizer()
    return FifoPrioritizer()
