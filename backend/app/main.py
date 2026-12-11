"""
AI Coffee POS / Orchestration / Middleware API — application entry.

Routes live in app.routers.*; this module wires middleware, startup, and includes.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import database as db
from app.middleware import RequestContextMiddleware, configure_logging
from app.routers import ALL_ROUTERS

configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    db.seed_sample_if_empty()
    yield


app = FastAPI(
    title="AI Coffee POS / Orchestration / Middleware API",
    version="1.3.0",
    description="Aligned with AIC-POS-SYS-001 · AIC-MW-001-ZH v1.1 · AIC-ORCH-001-ZH v1.1",
    lifespan=lifespan,
)

# CORS — static frontend on alternate ports
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "http://127.0.0.1:8080",
        "http://localhost:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

# Request-ID + structured access log
app.add_middleware(RequestContextMiddleware)

for _router in ALL_ROUTERS:
    app.include_router(_router)
