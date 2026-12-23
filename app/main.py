import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from app.api import consent, erasure, eval_ui, proxy
from app.config import Settings
from app.detection.pipeline import dpdp_shield_hybrid
from app.services.upstream import HTTP, Mock, Upstream
from app.storage.db import Store


def create_app(cfg: Settings | None = None, upstream: Upstream | None = None) -> FastAPI:
    for name in (
        "uvicorn.access",
        "uvicorn.error",
        "httpx",
        "httpcore",
        "sqlalchemy.engine",
        "python_multipart",
    ):
        logging.getLogger(name).disabled = True
    cfg = cfg or Settings()
    api = FastAPI(title="DPDP Shield", debug=False)
    api.state.cfg = cfg
    api.state.db = Store(cfg)
    api.state.upstream = upstream or (HTTP(cfg) if cfg.upstream_url else Mock())
    api.state.detector = dpdp_shield_hybrid

    @api.middleware("http")
    async def guard(request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception:
            response = proxy.failure(503, "Service unavailable. No retry without consent.")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @api.exception_handler(RequestValidationError)
    async def safe_validation(request: Request, exc: RequestValidationError):
        if request.url.path in {"/v1/chat/completions", "/demo/run"}:
            return await run_in_threadpool(proxy.process, request, None, True)
        return proxy.failure(422, "Check request fields.")

    api.include_router(consent.router)
    api.include_router(proxy.router)
    api.include_router(erasure.router)
    api.include_router(eval_ui.router)
    api.mount("/assets", StaticFiles(directory=eval_ui.UI))
    return api
