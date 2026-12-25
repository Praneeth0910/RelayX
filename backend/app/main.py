"""FastAPI application factory and request correlation middleware."""

import logging
import re
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes.customer_chat import router as customer_chat_router
from app.api.routes.customer_web_chat import CUSTOMER_ORIGIN_REJECTED_DETAIL
from app.api.routes.customer_web_chat import router as customer_web_chat_router
from app.api.routes.evaluation import EvaluationSessionStore
from app.api.routes.evaluation import router as evaluation_router
from app.api.routes.health import router as health_router
from app.api.routes.operations import router as operations_router
from app.api.routes.tenants import router as tenants_router
from app.core.config import Settings, get_settings
from app.core.customer_origin import CustomerOriginPolicy
from app.core.logging import configure_logging, request_id_var
from app.db.customer_runtime import (
    CustomerChatKeyProviders,
    build_customer_chat_runtime,
    load_customer_chat_key_providers_from_env,
)
from app.db.session import build_engine
from app.workers.entrypoints import build_worker_session_factory

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
logger = logging.getLogger("relayx.http")


def create_app(
    settings: Settings | None = None,
    *,
    customer_chat_keys: CustomerChatKeyProviders | None = None,
) -> FastAPI:
    """Create an isolated FastAPI application instance.

    Engine creation and customer-chat composition are lifespan-owned. Persistent
    customer chat is an explicit non-production acceptance capability and never
    falls back to development keys or the in-memory fixture router.
    """

    runtime_settings = settings or get_settings()
    configure_logging(runtime_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        engine = None
        try:
            engine = build_engine(runtime_settings.database_url)
            if runtime_settings.customer_chat_acceptance_enabled:
                try:
                    if runtime_settings.app_env not in {"local", "test", "staging"}:
                        raise ValueError(
                            "customer chat acceptance is not allowed in this environment"
                        )
                    if runtime_settings.tms_writes_enabled or not runtime_settings.tms_dry_run:
                        raise ValueError(
                            "customer chat acceptance requires TMS writes disabled and dry-run"
                        )
                    resolved_keys = (
                        customer_chat_keys
                        if customer_chat_keys is not None
                        else load_customer_chat_key_providers_from_env()
                    )
                    customer_origin_policy = CustomerOriginPolicy(
                        runtime_settings.customer_chat_allowed_origins,
                        app_env=runtime_settings.app_env,
                    )
                    customer_chat_runtime = build_customer_chat_runtime(
                        engine,
                        keys=resolved_keys,
                    )
                    worker_session_factory = build_worker_session_factory(engine)
                except Exception:
                    raise RuntimeError(
                        "Customer web-chat acceptance runtime could not be initialized safely."
                    ) from None

                # Publish state only after the complete provider graph validates.
                application.state.customer_chat_runtime = customer_chat_runtime
                application.state.customer_session_provider = customer_chat_runtime.session_provider
                application.state.customer_chat_persistence = customer_chat_runtime.persistence
                application.state.customer_chat_service = customer_chat_runtime.chat_service
                application.state.customer_origin_policy = customer_origin_policy
                application.state.customer_chat_worker_session_factory = worker_session_factory

            application.state.engine = engine
            yield
        finally:
            if engine is not None:
                engine.dispose()

    application = FastAPI(
        title=runtime_settings.app_name,
        version=runtime_settings.app_version or __version__,
        description="RelayX NDR recovery backend foundation",
        lifespan=lifespan,
    )
    application.state.settings = runtime_settings

    @application.exception_handler(HTTPException)
    async def sanitized_operator_http_error(
        request: Request,
        exc: HTTPException,
    ) -> JSONResponse:
        """Keep takeover/release permission failures on the documented safe envelope."""

        path = request.url.path
        is_ownership_mutation = path.startswith("/api/v1/ops/conversations/") and path.endswith(
            ("/takeover", "/release")
        )
        if (
            path.startswith("/api/v1/customer/")
            and exc.status_code == 403
            and exc.detail == CUSTOMER_ORIGIN_REJECTED_DETAIL
        ):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "error": {
                        "code": "CUSTOMER_ORIGIN_NOT_ALLOWED",
                        "message": "The customer request origin is not allowed.",
                        "retryable": False,
                        "request_id": str(getattr(request.state, "request_id", "")),
                        "field_errors": [],
                    }
                },
                headers=exc.headers,
            )
        if is_ownership_mutation and exc.status_code == 403:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Operator permission denied.",
                        "retryable": False,
                        "request_id": str(getattr(request.state, "request_id", "")),
                        "field_errors": [],
                    }
                },
                headers=exc.headers,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": jsonable_encoder(exc.detail)},
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def sanitized_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Return field-safe validation errors without echoing submitted values."""

        path = request.url.path
        if path.startswith("/api/eval/"):
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                content={
                    "error": {
                        "code": "INVALID_EVALUATION_REQUEST",
                        "message": "The evaluation request is invalid.",
                        "retryable": False,
                        "request_id": str(getattr(request.state, "request_id", "")),
                    }
                },
            )
        if path.startswith("/api/v1/customer/"):
            locations = [tuple(error.get("loc", ())) for error in exc.errors()]
            missing_idempotency_key = any(
                len(location) >= 2
                and location[0] == "header"
                and str(location[1]).lower() == "idempotency-key"
                for location in locations
            )
            return JSONResponse(
                status_code=400 if missing_idempotency_key else 422,
                content={
                    "error": {
                        "code": "IDEMPOTENCY_KEY_REQUIRED"
                        if missing_idempotency_key
                        else "VALIDATION_ERROR",
                        "message": (
                            "Idempotency-Key header is required."
                            if missing_idempotency_key
                            else "The customer request is invalid. Check the documented fields."
                        ),
                        "retryable": False,
                        "request_id": str(getattr(request.state, "request_id", "")),
                        "field_errors": [],
                    }
                },
            )
        is_ownership_mutation = path.startswith("/api/v1/ops/conversations/") and path.endswith(
            ("/takeover", "/release")
        )
        if not is_ownership_mutation:
            return await request_validation_exception_handler(request, exc)

        locations = [tuple(error.get("loc", ())) for error in exc.errors()]
        missing_idempotency_key = any(
            len(location) >= 2
            and location[0] == "header"
            and str(location[1]).lower() == "idempotency-key"
            for location in locations
        )
        http_status = 400 if missing_idempotency_key else 422
        code = "INVALID_REQUEST" if missing_idempotency_key else "POLICY_VALIDATION_FAILED"
        message = (
            "Idempotency-Key header is required."
            if missing_idempotency_key
            else "The request is invalid. Check the documented fields and allowed values."
        )
        request_id = str(getattr(request.state, "request_id", ""))
        return JSONResponse(
            status_code=http_status,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "retryable": False,
                    "request_id": request_id,
                    "field_errors": [
                        {
                            "field": str(location[-1]) if location else "request",
                            "code": "MISSING_HEADER"
                            if missing_idempotency_key
                            else "INVALID_FIELD",
                        }
                        for location in locations
                    ],
                }
            },
        )

    application.include_router(health_router)
    # The in-memory CustomerChatStore is test-only. The persistent router is
    # opt-in and is never mounted alongside the fixture router.
    if runtime_settings.customer_chat_acceptance_enabled:
        application.include_router(customer_web_chat_router)
    elif runtime_settings.app_env == "test":
        application.include_router(customer_chat_router)
    application.include_router(operations_router)
    application.include_router(tenants_router)
    if runtime_settings.enable_eval_endpoints:
        application.state.evaluation_sessions = EvaluationSessionStore()
        application.include_router(evaluation_router)

    @application.middleware("http")
    async def request_context(request: Request, call_next) -> Response:
        supplied_id = request.headers.get("X-Request-ID", "")
        request_id = supplied_id if _REQUEST_ID_PATTERN.fullmatch(supplied_id) else str(uuid4())
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        response: Response | None = None
        try:
            response = await call_next(request)
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            route = request.scope.get("route")
            route_template = getattr(route, "path", "/unmatched")
            logger.info(
                "request completed",
                extra={
                    "request_id": request_id,
                    "route": route_template,
                    "method": request.method,
                    "status_code": response.status_code if response else 500,
                    "duration_ms": duration_ms,
                },
            )
            if response is not None:
                response.headers["X-Request-ID"] = request_id
            request_id_var.reset(token)

    return application


app = create_app()
