"""FastAPI app: JSON API under /api and the web UI at /."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .agent import build_planner
from .config import Settings
from .rag import build_knowledge_base
from .sandbox import Sandbox
from .service import IncidentService, ServiceError

STATIC = Path(__file__).parent / "static"


def create_app(settings: Settings | None = None, planner=None, kb=None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sandbox = Sandbox()
        sandbox.start()
        app.state.service = IncidentService(
            sandbox, kb or build_knowledge_base(settings), planner or build_planner(settings), settings,
            max_per_hour=int(os.getenv("MAX_MODEL_CALLS_PER_HOUR", "60")))
        yield
        sandbox.stop()

    app = FastAPI(title="IncidentPilot", lifespan=lifespan)

    @app.exception_handler(ServiceError)
    async def handle_service_error(_, exc: ServiceError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.get("/api/health")
    def health():
        return {"status": "ok", **app.state.service.modes()}

    @app.get("/api/findings")
    def findings():
        return app.state.service.list_findings()

    @app.post("/api/findings/{finding_id}/plan")
    def plan(finding_id: str):
        return app.state.service.plan(finding_id)

    @app.post("/api/findings/{finding_id}/approve")
    def approve(finding_id: str):
        return app.state.service.approve(finding_id)

    @app.get("/api/incidents")
    def incidents():
        return list(app.state.service.incidents.values())

    @app.get("/api/audit")
    def audit():
        return list(reversed(app.state.service.audit))

    @app.get("/api/search")
    def search(q: str = Query(min_length=3, max_length=300)):
        return app.state.service.search(q)

    @app.post("/api/sandbox/reset")
    def reset():
        app.state.service.reset()
        return {"status": "reset"}

    app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
    return app
