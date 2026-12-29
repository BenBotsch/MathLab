"""Size limits of request bodies (ARCH §18.3; F-14.29).

FastAPI reads a body into memory before the model of the endpoint checks it. ``LimitedRoute``
bounds that: every endpoint that takes a body has a limit in bytes, and a larger request is
answered with ``413`` and the type ``PAYLOAD_TOO_LARGE`` before its body is complete in memory.
A ``Content-Length`` above the limit is refused without reading anything. A body without that
header, or longer than it says, is refused with the first chunk that exceeds the limit.

``max_body_bytes`` states a limit once, in the OpenAPI field ``x-max-body-bytes`` of the operation;
the check reads the same value, so description and behaviour cannot differ. The limit counts the
bytes of the JSON text, not the characters of a field. The limits of the models still apply.

The server answers without waiting for the rest. Many clients, such as ``urllib``, read the answer
only after they sent everything, and see a broken connection if the server closes before.
``UnreadBodyMiddleware`` therefore reads and discards the rest after the answer, for at most
``DISCARD_SECONDS``, and then closes the connection (F-14.35). It does so for every answer that
does not wait for the body, such as a ``404`` (F-14.36). ``mathlab sources import`` checks the size
before sending (F-14.33).

The ``max_body_size`` of FastAPI is not used: for a ``Content-Length`` above the limit it replaces
the answer by plain text, without type and trace id.
"""

from collections.abc import Callable, Coroutine
from typing import Any

import anyio
from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mathlab.api.errors import STATUS, ErrorResponse, ErrorType
from mathlab.problems.source_import import MAX_DOCUMENT_BYTES

LIMIT_FIELD = "x-max-body-bytes"

DEFAULT_MAX_BODY_BYTES = 1024 * 1024
"""For bodies of ids, numbers and short texts."""

TEXT_MAX_BODY_BYTES = 4 * 1024 * 1024
"""For bodies with a problem, a proof or both. A field holds up to 100,000 characters, and JSON
may write one character in twelve bytes (``\\ud83d\\ude00``)."""

SOURCE_MAX_BODY_BYTES = 3 * MAX_DOCUMENT_BYTES + DEFAULT_MAX_BODY_BYTES
"""For a document and its description. Base64 adds a third. JSON that escapes everything outside
ASCII writes a character of two or four UTF-8 bytes in three times its size, which is the worst
case of a text apart from control characters."""

DISCARD_SECONDS = 10.0
"""How long the rest of an unread body is read and discarded before the connection is closed."""

_BODY_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def max_body_bytes(limit: int) -> dict[str, Any]:
    """The ``openapi_extra`` of an endpoint whose body may have up to ``limit`` bytes."""
    return {LIMIT_FIELD: limit}


class LimitedRoute(APIRoute):
    """A route that refuses a body above its limit; ``route_class`` of the writing routers.

    Without ``max_body_bytes`` the limit is ``DEFAULT_MAX_BODY_BYTES``.
    """

    def __init__(self, path: str, endpoint: Callable[..., Any], **options: Any) -> None:
        if _BODY_METHODS.intersection(options.get("methods") or ()):
            extra = {LIMIT_FIELD: DEFAULT_MAX_BODY_BYTES, **(options.get("openapi_extra") or {})}
            options["openapi_extra"] = extra
            options["responses"] = {
                **(options.get("responses") or {}),
                STATUS[ErrorType.PAYLOAD_TOO_LARGE]: {
                    "model": ErrorResponse,
                    "description": f"Request body larger than {extra[LIMIT_FIELD]} bytes",
                },
            }
        super().__init__(path, endpoint, **options)

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()
        limit: int | None = (self.openapi_extra or {}).get(LIMIT_FIELD)
        if limit is None:
            return handler

        async def limited(request: Request) -> Response:
            if _declared_length(request) > limit:
                raise _too_large(limit)
            return await handler(Request(request.scope, _counting(request, limit)))

        return limited


class UnreadBodyMiddleware:
    """Lets the client finish sending a body the answer did not wait for, in ``DISCARD_SECONDS``.

    The client gets the complete answer first; only the end of the response waits. The answer says
    ``Connection: close``, so the server closes afterwards even if the client keeps sending.
    Without it, uvicorn would read the rest of a keep-alive connection without any limit.
    A request without a body, or whose body was read, keeps its connection.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        unread, discard = _announces_body(scope), False

        async def tracked_receive() -> Message:
            nonlocal unread
            message = await receive()
            unread = message["type"] == "http.request" and message.get("more_body", False)
            return message

        async def discarding_send(message: Message) -> None:
            nonlocal discard
            if message["type"] == "http.response.start":
                discard = unread
                if discard:
                    headers = [*message.get("headers", ()), (b"connection", b"close")]
                    message = {**message, "headers": headers}
            elif discard and not message.get("more_body", False):
                await send({**message, "more_body": True})
                with anyio.move_on_after(DISCARD_SECONDS):
                    while unread:
                        await tracked_receive()
                message = {"type": "http.response.body", "body": b"", "more_body": False}
            await send(message)

        await self.app(scope, tracked_receive, discarding_send)


def _announces_body(scope: Scope) -> bool:
    headers = Headers(scope=scope)
    return "transfer-encoding" in headers or headers.get("content-length", "0") != "0"


def _declared_length(request: Request) -> int:
    """``Content-Length`` of ``request``; 0 if unreadable, the stream is counted anyway."""
    try:
        return int(request.headers.get("content-length", "0"))
    except ValueError:
        return 0


def _counting(request: Request, limit: int) -> Callable[[], Coroutine[Any, Any, Message]]:
    received = 0

    async def receive() -> Message:
        nonlocal received
        message = await request.receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _too_large(limit)
        return message

    return receive


def _too_large(limit: int) -> HTTPException:
    # Not an ApiError: FastAPI turns every other exception while reading a body into a 400.
    return HTTPException(
        STATUS[ErrorType.PAYLOAD_TOO_LARGE], f"request body is larger than {limit} bytes"
    )


__all__ = [
    "DEFAULT_MAX_BODY_BYTES",
    "DISCARD_SECONDS",
    "LIMIT_FIELD",
    "SOURCE_MAX_BODY_BYTES",
    "TEXT_MAX_BODY_BYTES",
    "LimitedRoute",
    "UnreadBodyMiddleware",
    "max_body_bytes",
]
