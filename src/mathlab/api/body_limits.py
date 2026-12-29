"""Size limits of request bodies (ARCH §18.3; F-14.29).

FastAPI reads a body into memory before the model of the endpoint checks it. ``LimitedRoute``
bounds that: every endpoint that takes a body has a limit in bytes, and a larger request is
answered with ``413`` and the type ``PAYLOAD_TOO_LARGE`` before its body is complete in memory.
A ``Content-Length`` above the limit is refused without reading anything. A body without that
header, or longer than it says, is refused with the first chunk that exceeds the limit.

``max_body_bytes`` states a limit once, in the OpenAPI field ``x-max-body-bytes`` of the operation;
the check reads the same value, so description and behaviour cannot differ. The limit counts the
bytes of the JSON text, not the characters of a field. The limits of the models still apply.

The server answers without waiting for the rest. After a request with ``Connection: close``, which
``urllib`` always sends, it closes at once; a client that is still sending then sees a broken
connection instead of the answer. ``mathlab sources import`` therefore checks the size before
sending (F-14.33). On a keep-alive connection uvicorn reads and discards the rest. Its first byte
cancels the keep-alive timeout, so a client that never completes the body holds the connection
open, even if it falls silent (F-14.35).

The ``max_body_size`` of FastAPI is not used: for a ``Content-Length`` above the limit it replaces
the answer by plain text, without type and trace id.
"""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException
from starlette.types import Message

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
    "LIMIT_FIELD",
    "SOURCE_MAX_BODY_BYTES",
    "TEXT_MAX_BODY_BYTES",
    "LimitedRoute",
    "max_body_bytes",
]
