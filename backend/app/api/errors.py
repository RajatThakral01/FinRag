"""
One error shape for every failure:

    {"error": {"code": "rate_limited", "message": "...", "request_id": "ab12…", "fields": [...]}}
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_var

logger = logging.getLogger(__name__)

STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "upstream_error",
    503: "service_unavailable",
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers


def body(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {
        "error": {"code": code, "message": message, "request_id": request_id_var.get(), **extra}
    }


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, e: ApiError) -> JSONResponse:
        return JSONResponse(body(e.code, e.message), status_code=e.status, headers=e.headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, e: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(e.status_code, "error")
        message = e.detail if isinstance(e.detail, str) else code.replace("_", " ")
        return JSONResponse(body(code, message), status_code=e.status_code, headers=e.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, e: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
            for err in e.errors()
        ]
        summary = "; ".join(f"{f['field']}: {f['message']}" for f in fields[:3])
        return JSONResponse(
            body("validation_error", summary or "Invalid request", fields=fields), status_code=422
        )

    @app.exception_handler(OperationalError)
    async def database_down(_: Request, e: OperationalError) -> JSONResponse:
        logger.error("database unavailable: %s", e.orig or e)
        return JSONResponse(
            body("service_unavailable", "The database is unavailable. Try again shortly."),
            status_code=503,
            headers={"Retry-After": "10"},
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, e: Exception) -> JSONResponse:
        # Runs in Starlette's outermost middleware, after the request context was reset.
        rid = getattr(request.state, "request_id", None) or request_id_var.get()
        token = request_id_var.set(rid)
        try:
            logger.exception("unhandled error")
            from app import alerts

            alerts.unhandled_error(e, request.url.path, rid)
            return JSONResponse(
                body("internal_error", "Something went wrong. Please try again."),
                status_code=500,
                headers={"X-Request-ID": rid},
            )
        finally:
            request_id_var.reset(token)


def from_exception(e: Exception) -> ApiError:
    """Map pipeline / upstream failures to API errors (used by the query endpoints)."""
    import anthropic

    from app.core.llm import LLMConfigError, LLMRefusalError

    if isinstance(e, ApiError):
        return e
    if isinstance(e, OperationalError):
        return ApiError(
            503, "service_unavailable", "The database is unavailable. Try again shortly."
        )
    if isinstance(e, LLMConfigError):
        return ApiError(503, "llm_not_configured", str(e))
    if isinstance(e, LLMRefusalError):
        return ApiError(422, "refused", str(e))
    if isinstance(e, anthropic.RateLimitError):
        return ApiError(429, "rate_limited", "The model is busy right now. Try again in a few seconds.",
                        headers={"Retry-After": "10"})  # fmt: skip
    if isinstance(e, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        from app import alerts

        alerts.send("The Anthropic API key was rejected; questions are failing.", key="llm-auth")
        return ApiError(503, "llm_not_configured", "The Anthropic API key was rejected.")
    if isinstance(e, anthropic.APIConnectionError | anthropic.InternalServerError):
        return ApiError(502, "llm_unavailable", "Could not reach the model. Try again shortly.")
    if isinstance(e, anthropic.APIStatusError):
        return ApiError(502, "upstream_error", "The model request failed. Try again shortly.")
    logger.exception("query failed", exc_info=e)
    from app import alerts

    alerts.unhandled_error(e, "query", request_id_var.get())
    return ApiError(500, "internal_error", "Something went wrong answering this question.")
