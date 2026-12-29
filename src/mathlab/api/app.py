"""FastAPI application skeleton (UI §16.4, §19; ARCH §18.2; F-14.01).

* Every route lives under the version prefix ``/api/v1``. A breaking change gets a new prefix;
  the OpenAPI document of a version is committed and checked for compatibility
  (``mathlab.api.openapi``).
* Every response carries the header ``X-Trace-Id``. A client may send its own UUID in that
  header to correlate a call; otherwise the server creates one. Error bodies repeat it.
* Every error is an ``ErrorResponse`` (``mathlab.api.errors``), including validation errors,
  unknown routes, engine errors and unexpected exceptions.
* Only requests whose ``Host`` is allowed are answered, and every response carries the
  protective headers of ``mathlab.api.hosts`` (F-24.13).
* Every endpoint that takes a body refuses one above its limit before reading it completely
  (``mathlab.api.body_limits``, F-14.29).

``GET /api/v1/health`` lives here; the read endpoints are in ``mathlab.api.read`` (F-14.02) and
answer ``UNAVAILABLE`` until ``create_app`` receives a ``ReadBackend``. Catch-up and the SSE
stream are in ``mathlab.api.stream`` (F-14.03) and also need the ``ResearchEventBus``.
The Control API is in ``mathlab.api.control`` (F-14.04) and needs a ``CommandService``. Starting
runs and the golden suite is in ``mathlab.api.runs`` (F-14.12) and needs a ``RunLauncher``.
The Model and Benchmark Laboratory is in ``mathlab.api.laboratory`` (F-21.06) and needs a
``Laboratory``.
"""

import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException
from starlette.routing import Mount, Route

from mathlab.access import LOCAL_PROFILE, Principal
from mathlab.api.body_limits import RefusedBodyMiddleware
from mathlab.api.control import CommandService
from mathlab.api.control import router as control_router
from mathlab.api.errors import (
    STATUS,
    ApiError,
    ErrorResponse,
    ErrorType,
    from_engine_error,
    from_http_status,
)
from mathlab.api.hosts import LOOPBACK_HOSTS, SECURITY_HEADERS, host_allowed, normalize_host
from mathlab.api.laboratory import router as laboratory_router
from mathlab.api.read import ReadBackend
from mathlab.api.read import router as read_router
from mathlab.api.runs import RunLauncher
from mathlab.api.runs import router as runs_router
from mathlab.api.stream import DEFAULT_KEEPALIVE_SECONDS
from mathlab.api.stream import router as stream_router
from mathlab.api.traces import router as traces_router
from mathlab.bus import ResearchEventBus
from mathlab.core.contracts import EngineError, FailureCode
from mathlab.core.tracing import bound_trace, span
from mathlab.laboratory import Laboratory
from mathlab.ops.span_archive import SpanArchive

API_VERSION = "1"
API_PREFIX = f"/api/v{API_VERSION}"
TRACE_HEADER = "X-Trace-Id"
# Read when an app is created; the test suite adds the host of its test client.
DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = LOOPBACK_HOSTS

log = logging.getLogger(__name__)


class Health(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["ok"]
    api_version: str


def trace_id(request: Request) -> UUID:
    """Trace id of ``request``, set by the middleware."""
    value: UUID = request.state.trace_id
    return value


def _incoming_trace_id(request: Request) -> UUID:
    raw = request.headers.get(TRACE_HEADER)
    if raw is not None:
        try:
            return UUID(raw)
        except ValueError:
            pass  # an invalid client value is replaced, not echoed
    return uuid4()


def _route_template(request: Request, status_code: int) -> str:
    """Route of ``request`` for its span, or ``unmatched``.

    The template, not the path: ids in paths would split one route into many.
    """
    route: str | None = getattr(request.scope.get("route"), "path", None)
    if route is not None:
        # A route of an included router lacks API_PREFIX, one of the app itself has it.
        return API_PREFIX + route.removeprefix(API_PREFIX)
    # Only FastAPI's own routes set "route". The API documentation and mounted files (the web
    # client) are plain Starlette routes and leave nothing but their endpoint (F-14.34).
    endpoint = request.scope.get("endpoint")
    for plain in request.app.routes:
        if isinstance(plain, Route) and plain.endpoint is endpoint:
            return plain.path
        # A mount matches every path below it, so only an answered one is known.
        if isinstance(plain, Mount) and plain.app is endpoint and status_code < 400:
            return f"{plain.path}/{{path}}"
    return "unmatched"


def _error(
    request: Request,
    error: ErrorType,
    message: str,
    *,
    failure_code: FailureCode | None = None,
    details: list[dict[str, object]] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=error,
        message=message,
        trace_id=trace_id(request),
        failure_code=failure_code,
        details=details,
    )
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True),
        status_code=STATUS[error],
        headers={TRACE_HEADER: str(body.trace_id)},
    )


_ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    "4XX": {"model": ErrorResponse, "description": "Client error"},
    "5XX": {"model": ErrorResponse, "description": "Server error"},
}


def create_app(
    read_backend: ReadBackend | None = None,
    event_bus: ResearchEventBus | None = None,
    command_service: CommandService | None = None,
    run_launcher: RunLauncher | None = None,
    *,
    keepalive_seconds: float = DEFAULT_KEEPALIVE_SECONDS,
    principal: Principal = LOCAL_PROFILE,
    span_archive: SpanArchive | None = None,
    laboratory: Laboratory | None = None,
    allowed_hosts: Sequence[str] | None = None,
) -> FastAPI:
    hosts = frozenset(
        normalize_host(h)
        for h in (DEFAULT_ALLOWED_HOSTS if allowed_hosts is None else allowed_hosts)
    )

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if run_launcher is not None:
            await run_launcher.close()

    app = FastAPI(
        title="MathLab API",
        lifespan=lifespan,
        version=API_VERSION,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        responses=_ERROR_RESPONSES,
    )

    @app.middleware("http")
    async def add_trace_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.trace_id = _incoming_trace_id(request)
        try:
            # Bound for the request, so a run started here inherits the id (F-23.01).
            with (
                bound_trace(request.state.trace_id),
                span("http.request", **{"http.request.method": request.method}) as current,
            ):
                host = request.headers.get("host")
                if host_allowed(host, hosts):
                    response = await call_next(request)
                else:
                    log.warning("rejected request for host %r", (host or "")[:200])
                    response = _error(request, ErrorType.FORBIDDEN, "host not allowed")
                current.set_attribute("http.route", _route_template(request, response.status_code))
                current.set_attribute("http.response.status_code", response.status_code)
        except Exception:  # unexpected errors still answer with a typed body
            log.exception("unhandled error, trace_id=%s", request.state.trace_id)
            response = _error(request, ErrorType.INTERNAL_ERROR, "internal error")
        response.headers[TRACE_HEADER] = str(request.state.trace_id)
        response.headers.update(SECURITY_HEADERS)
        return response

    # Added last, so it is the outermost and also sees an answer another middleware replaced.
    app.add_middleware(RefusedBodyMiddleware)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error(request, exc.error, exc.message)

    @app.exception_handler(EngineError)
    async def engine_error(request: Request, exc: EngineError) -> JSONResponse:
        error, code = from_engine_error(exc)
        message = str(exc) if error is not ErrorType.INTERNAL_ERROR else "internal error"
        return _error(request, error, message or error.value, failure_code=code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(e.get("loc", ())), "msg": str(e.get("msg", "")), "type": e.get("type")}
            for e in exc.errors()
        ]
        return _error(request, ErrorType.VALIDATION_ERROR, "invalid request", details=details)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return _error(request, from_http_status(exc.status_code), str(exc.detail))

    @app.get(f"{API_PREFIX}/health", tags=["system"])
    async def health() -> Health:
        return Health(status="ok", api_version=API_VERSION)

    app.state.read_backend = read_backend
    app.state.event_bus = event_bus
    app.state.command_service = command_service
    app.state.run_launcher = run_launcher
    app.state.keepalive_seconds = keepalive_seconds
    app.state.principal = principal
    app.state.span_archive = span_archive
    app.state.laboratory = laboratory
    app.include_router(read_router, prefix=API_PREFIX)
    app.include_router(stream_router, prefix=API_PREFIX)
    app.include_router(control_router, prefix=API_PREFIX)
    app.include_router(runs_router, prefix=API_PREFIX)
    app.include_router(traces_router, prefix=API_PREFIX)
    app.include_router(laboratory_router, prefix=API_PREFIX)
    return app


__all__ = ["API_PREFIX", "API_VERSION", "TRACE_HEADER", "Health", "create_app", "trace_id"]
