"""FastAPI application factory."""

import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app import alerts
from app.api import errors
from app.api.middleware import BodyLimit, SecurityHeaders
from app.api.routes import (
    admin,
    auth,
    chunks,
    companies,
    documents,
    health,
    jobs,
    public,
    sessions,
)
from app.api.web import WebApp, find_dist, inline_script_hashes
from app.auth import forget_new_visitor, set_cookie
from app.core import checks
from app.core.config import settings
from app.core.logging import configure_logging, request_id_var
from app.db.engine import DatabaseError, check_database

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"
_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")  # caller-supplied IDs end up in logs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        check_database()
    except DatabaseError as e:  # keep serving so /health can explain what's wrong
        logger.error("%s", e)
    stop = None
    if settings.worker_in_process:
        from app.worker import start_in_thread

        stop = start_in_thread()
    logger.info("FinRAG API ready (model=%s)", settings.llm_model)
    yield
    if stop is not None:
        stop.set()


def create_app() -> FastAPI:
    configure_logging(settings.log_level, json_output=settings.environment == "production")
    checks.enforce(settings)  # refuses to start on an unsafe production config
    alerts.init_sentry()

    app = FastAPI(
        title="FinRAG API",
        description="Verified, cited answers from SEC filings.",
        version=health.VERSION,
        lifespan=lifespan,
    )
    dist = find_dist(settings.web_dist)

    # Middleware added first runs innermost. Body limits sit right around the routes (inside
    # the request-context middleware, which would otherwise wrap their error in a task group);
    # security headers are added last so they wrap every response.
    app.add_middleware(BodyLimit, upload_paths=(f"{API_PREFIX}/documents",))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("X-Request-ID", "")
        rid = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex[:12]
        token = request_id_var.set(rid)
        request.state.request_id = rid  # for error handlers that run outside this middleware
        started = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            visitor = getattr(request.state, "new_visitor", None)
            if visitor and response.status_code >= 400:
                # a failed first request leaves no identity behind (QA F-05)
                await run_in_threadpool(forget_new_visitor, visitor)
            elif visitor and "set-cookie" not in response.headers:
                set_cookie(response, visitor)  # streamed responses skip the dependency's cookie
            logger.info(
                "%s %s -> %s",
                request.method,
                request.url.path,
                response.status_code,
                extra={"duration_ms": round((time.perf_counter() - started) * 1000)},
            )
            return response
        finally:
            request_id_var.reset(token)

    hashes = inline_script_hashes((dist / "index.html").read_text()) if dist else []
    app.add_middleware(SecurityHeaders, script_hashes=hashes)

    errors.install(app)

    v1 = APIRouter(prefix=API_PREFIX)
    for module in (health, auth, sessions, documents, chunks, companies, jobs, public, admin):
        v1.include_router(module.router)
    app.include_router(v1)
    app.include_router(health.router, include_in_schema=False)  # /health, /ready for probes
    if dist is not None:
        app.mount("/", WebApp(dist), name="web")  # the built frontend, same origin
        logger.info("serving web app from %s", dist)
    return app


app = create_app()
