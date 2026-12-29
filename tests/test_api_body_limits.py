"""Size limits of request bodies (F-14.29).

A request above the limit of its endpoint is answered with ``PAYLOAD_TOO_LARGE`` before its body
is read completely; one at the limit is accepted. The limit is part of the OpenAPI document.
"""

import json
import socket
import time
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import anyio
import pytest

from mathlab.api import API_PREFIX, TRACE_HEADER, body_limits, create_app
from mathlab.api.body_limits import (
    DEFAULT_MAX_BODY_BYTES,
    LIMIT_FIELD,
    SOURCE_MAX_BODY_BYTES,
    TEXT_MAX_BODY_BYTES,
)
from mathlab.api.hosts import SECURITY_HEADERS
from mathlab.problems.source_import import MAX_DOCUMENT_BYTES
from test_api_runs import StoreWithRunIds
from test_cli import call, serve
from test_problem_runs import LEAN, Api

JSON = {"content-type": "application/json"}
CHUNK = 64 * 1024
DATASET = {"kind": "DATASET", "title": "t", "media_type": "text/csv", "content": "a,b\n1,2\n"}


def operations() -> dict[tuple[str, str], dict[str, Any]]:
    """Every operation of the API that takes a body."""
    return {
        (method.upper(), path): operation
        for path, item in create_app().openapi()["paths"].items()
        for method, operation in item.items()
        if "requestBody" in operation
    }


OPERATIONS = operations()


@pytest.fixture
def store() -> StoreWithRunIds:
    return StoreWithRunIds()


@pytest.fixture
def api(tmp_path: Path, store: StoreWithRunIds) -> Iterator[Api]:
    with Api(tmp_path, store) as value:
        yield value


@pytest.fixture
def url(tmp_path: Path, store: StoreWithRunIds) -> Iterator[str]:
    yield from serve(Api(tmp_path, store).app)


def padded(body: dict[str, Any], size: int) -> bytes:
    """``body`` as JSON of exactly ``size`` bytes; the padding is white space."""
    return json.dumps(body).encode().ljust(size)


class Upload:
    """One request sent chunk by chunk straight to the app.

    ``read`` counts the bytes it asked for before it answered, ``discarded`` those after that.
    """

    def __init__(
        self, app: Any, method: str, path: str, size: int, length: str | None = None
    ) -> None:
        self.read = 0
        self.discarded = 0
        self.status = 0
        self.headers: dict[str, str] = {}
        self.body = b""
        headers = {"host": "127.0.0.1", **JSON}
        if length is None:
            headers["transfer-encoding"] = "chunked"
        else:
            headers["content-length"] = length
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
            "client": ("127.0.0.1", 1),
            "server": ("127.0.0.1", 80),
        }

        async def receive() -> dict[str, Any]:
            sent = self.read + self.discarded
            chunk = b" " * min(CHUNK, size - sent)
            if self.status:
                self.discarded += len(chunk)
            else:
                self.read += len(chunk)
            return {"type": "http.request", "body": chunk, "more_body": sent + len(chunk) < size}

        async def send(message: Any) -> None:
            if message["type"] == "http.response.start":
                self.status = message["status"]
                self.headers = {k.decode().lower(): v.decode() for k, v in message["headers"]}
            else:
                self.body += message.get("body", b"")

        async def run() -> None:
            await app(scope, receive, send)

        anyio.run(run)

    def assert_refused(self, limit: int) -> None:
        assert self.status == 413, self.body
        answer = json.loads(self.body)
        assert answer["error"] == "PAYLOAD_TOO_LARGE" and str(limit) in answer["message"]
        assert self.headers[TRACE_HEADER.lower()] == str(UUID(answer["trace_id"]))
        for name, value in SECURITY_HEADERS.items():
            assert self.headers[name.lower()] == value
        assert self.headers["connection"] == "close"


def concrete(path: str) -> str:
    """``path`` with a value for every parameter; a UUID is also a valid profile name."""
    return "/".join(str(uuid4()) if part.startswith("{") else part for part in path.split("/"))


@pytest.mark.parametrize("operation", OPERATIONS, ids=" ".join)
def test_every_endpoint_with_a_body_states_and_applies_its_limit(
    operation: tuple[str, str],
) -> None:
    method, path = operation
    described = OPERATIONS[operation]
    limit = described[LIMIT_FIELD]
    assert str(limit) in described["responses"]["413"]["description"]

    declared = Upload(create_app(), method, concrete(path), 2 * limit, length=str(limit + 1))
    declared.assert_refused(limit)
    assert declared.read == 0
    assert declared.discarded == 2 * limit

    streamed = Upload(create_app(), method, concrete(path), 2 * limit)
    streamed.assert_refused(limit)
    assert limit < streamed.read <= limit + CHUNK

    # At the limit the endpoint reads the body and judges its content.
    exact = Upload(create_app(), method, concrete(path), limit, length=str(limit))
    assert exact.read == limit and exact.status == 422, exact.body
    assert "connection" not in exact.headers


def test_the_limits_follow_the_bodies() -> None:
    limits = {path: described[LIMIT_FIELD] for (_, path), described in OPERATIONS.items()}
    larger = {
        path.removeprefix(API_PREFIX): limit
        for path, limit in limits.items()
        if limit != DEFAULT_MAX_BODY_BYTES
    }
    assert larger == {
        "/workflow-runs": TEXT_MAX_BODY_BYTES,
        "/problems": TEXT_MAX_BODY_BYTES,
        "/runs/{run_id}/proposals": TEXT_MAX_BODY_BYTES,
        "/sources": SOURCE_MAX_BODY_BYTES,
    }


@pytest.mark.parametrize("length", ["10", "-1", "many", "9" * 5000])
def test_a_wrong_content_length_does_not_lift_the_limit(length: str) -> None:
    path = f"{API_PREFIX}/runs"
    upload = Upload(create_app(), "POST", path, 2 * DEFAULT_MAX_BODY_BYTES, length=length)
    upload.assert_refused(DEFAULT_MAX_BODY_BYTES)
    assert upload.read <= DEFAULT_MAX_BODY_BYTES + CHUNK


@pytest.mark.parametrize(
    ("path", "body", "limit"),
    [("/problems", LEAN, TEXT_MAX_BODY_BYTES), ("/sources", DATASET, SOURCE_MAX_BODY_BYTES)],
)
def test_a_request_at_the_limit_is_accepted_and_one_byte_more_is_not(
    api: Api, store: StoreWithRunIds, path: str, body: dict[str, Any], limit: int
) -> None:
    url = API_PREFIX + path
    refused = api.client.post(url, content=padded(body, limit + 1), headers=JSON)
    assert refused.status_code == 413 and refused.json()["error"] == "PAYLOAD_TOO_LARGE"
    assert store.events == []
    accepted = api.client.post(url, content=padded(body, limit), headers=JSON)
    assert accepted.status_code == 201, accepted.text
    assert len(store.events) == 1


def test_the_largest_texts_a_model_allows_fit(api: Api) -> None:
    # Outside the basic plane JSON escapes one character as two units of six bytes.
    text = "\U0001d53d" * 100_000
    body = {"format": "TEXT", "title": "t", "content": text, "informal_statement": text}
    raw = json.dumps(body).encode()
    assert len(raw) > 2_400_000
    response = api.client.post(f"{API_PREFIX}/problems", content=raw, headers=JSON)
    assert response.status_code == 201, response.text


def test_the_largest_document_fits_with_every_character_escaped(api: Api) -> None:
    raw = json.dumps({**DATASET, "content": "ж" * (MAX_DOCUMENT_BYTES // 2)}).encode()
    assert len(raw) > 3 * MAX_DOCUMENT_BYTES
    response = api.client.post(f"{API_PREFIX}/sources", content=raw, headers=JSON)
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("chunked", [False, True])
def test_the_real_server_answers_before_the_body_is_sent(
    url: str, store: StoreWithRunIds, chunked: bool
) -> None:
    address = urlsplit(url)
    assert address.hostname is not None and address.port is not None
    limit = DEFAULT_MAX_BODY_BYTES
    length = "Transfer-Encoding: chunked" if chunked else f"Content-Length: {limit + 1}"
    head = (
        f"POST {API_PREFIX}/runs HTTP/1.1\r\nHost: {address.netloc}\r\n"
        f"Content-Type: application/json\r\n{length}\r\n\r\n"
    )
    with socket.create_connection((address.hostname, address.port), timeout=10) as connection:
        connection.sendall(head.encode())
        if chunked:  # no final chunk: the body is never complete
            connection.sendall(b"%x\r\n" % (limit + 1) + b" " * (limit + 1) + b"\r\n")
        answer = b""
        while b"}" not in answer and (part := connection.recv(CHUNK)):
            answer += part
    assert answer.startswith(b"HTTP/1.1 413") and b"PAYLOAD_TOO_LARGE" in answer
    assert store.events == []


@pytest.mark.parametrize("connection_header", ["close", "keep-alive"])
@pytest.mark.parametrize("sends_on", [True, False], ids=["trickling", "silent"])
@pytest.mark.parametrize(
    ("path", "host", "status"),
    [
        ("/sources", None, 413),
        ("/sources", "evil.example", 403),
        ("/unknown", None, 404),
        ("/health", None, 405),
    ],
)
def test_the_real_server_closes_a_refused_connection_in_time(
    url: str,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    host: str | None,
    status: int,
    connection_header: str,
    sends_on: bool,
) -> None:
    # F-14.35, F-14.36: uvicorn alone would read as long as the client does not complete the body.
    monkeypatch.setattr(body_limits, "DISCARD_SECONDS", 0.5)
    address = urlsplit(url)
    assert address.hostname is not None and address.port is not None
    head = (
        f"POST {API_PREFIX}{path} HTTP/1.1\r\nHost: {host or address.netloc}\r\n"
        f"Connection: {connection_header}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {SOURCE_MAX_BODY_BYTES + 1}\r\n\r\n"
    )
    with socket.create_connection((address.hostname, address.port), timeout=0.1) as connection:
        connection.sendall(head.encode() + b" ")
        answer, closed = b"", False
        # Below the keep-alive timeout of the server (5 s), which would also close a silent one.
        deadline = time.monotonic() + 4
        while not closed and time.monotonic() < deadline:
            try:
                if sends_on:
                    connection.sendall(b" ")
                part = connection.recv(CHUNK)
                answer, closed = answer + part, not part
            except TimeoutError:
                continue
            except ConnectionError:
                closed = True
    assert closed
    assert answer.startswith(b"HTTP/1.1 %d" % status) and b'"trace_id"' in answer


def test_a_request_without_unread_body_keeps_its_connection(url: str) -> None:
    connection = HTTPConnection(urlsplit(url).netloc, timeout=10)
    used = []
    for method, path, body, status in [
        ("GET", "/health", None, 200),
        ("GET", "/unknown", None, 404),
        ("POST", "/unknown", b"", 404),
        ("POST", "/problems", b"{}", 422),
        ("POST", "/problems", json.dumps(LEAN).encode(), 201),
    ]:
        connection.request(method, API_PREFIX + path, body, JSON)
        used.append(connection.sock)
        answer = connection.getresponse()
        answer.read()
        assert (answer.status, answer.getheader("connection")) == (status, None)
    connection.close()
    assert all(sock is used[0] for sock in used)


@pytest.mark.parametrize("connection_header", ["close", "keep-alive"])
def test_a_client_that_reads_only_after_sending_gets_the_refusal(
    url: str, connection_header: str
) -> None:
    # As urllib does (F-14.35). The pause makes sure that the server answered before the body.
    address = urlsplit(url)
    assert address.hostname is not None and address.port is not None
    size = 4 * TEXT_MAX_BODY_BYTES
    head = (
        f"POST {API_PREFIX}/problems HTTP/1.1\r\nHost: {address.netloc}\r\n"
        f"Connection: {connection_header}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {size}\r\n\r\n"
    )
    answer = b""
    with socket.create_connection((address.hostname, address.port), timeout=10) as connection:
        connection.sendall(head.encode())
        time.sleep(0.5)
        for _ in range(size // CHUNK):
            connection.sendall(b" " * CHUNK)
        while part := connection.recv(CHUNK):
            answer += part
    assert answer.startswith(b"HTTP/1.1 413") and b"PAYLOAD_TOO_LARGE" in answer


@pytest.mark.parametrize(
    ("size", "reason"),
    [
        (100_001, "content: String should have at most 100000 characters"),
        (20 * 1024 * 1024, f"request body is larger than {TEXT_MAX_BODY_BYTES} bytes"),
    ],
)
def test_the_cli_names_the_size_of_a_problem_over_the_limit(
    url: str,
    store: StoreWithRunIds,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    size: int,
    reason: str,
) -> None:
    file = tmp_path / "big.txt"
    file.write_bytes(b"a" * size)
    code, text = call(url, "problems", "import", str(file), "--format", "TEXT", "--title", "Big")
    assert (code, text) == (1, "")
    assert reason in capsys.readouterr().err
    assert store.events == []
