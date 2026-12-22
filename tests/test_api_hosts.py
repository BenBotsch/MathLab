"""Host check and protective headers of the API (F-24.13)."""

import logging

import pytest
from fastapi.testclient import TestClient

from mathlab.api.app import create_app
from mathlab.api.hosts import (
    LOOPBACK_HOSTS,
    SECURITY_HEADERS,
    allowed_hosts_from_env,
    host_allowed,
)
from mathlab.server import bound_host


def client(*extra: str) -> TestClient:
    return TestClient(create_app(allowed_hosts=(*LOOPBACK_HOSTS, *extra)))


def get(test: TestClient, host: str, path: str = "/api/v1/health") -> int:
    return test.get(path, headers={"Host": host}).status_code


@pytest.mark.parametrize(
    "host",
    ["localhost", "LocalHost:5173", "127.0.0.1:8000", "[::1]:8000", "[0:0::1]", "localhost."],
)
def test_loopback_hosts_are_answered(host: str) -> None:
    assert get(client(), host) == 200


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "evil.example:8000",
        "localhost.evil.example",
        "127.0.0.1.evil.example",
        "evil.example@localhost",
        "localhost:80@evil.example",
        "::1",
        "[localhost]:x",
        "",
        "testserver",
    ],
)
def test_other_hosts_are_refused(host: str) -> None:
    assert get(client(), host) == 403


def test_a_refused_request_reaches_no_route_and_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        response = client().post("/api/v1/runs", json={}, headers={"Host": "evil.example"})

    body = response.json()
    assert response.status_code == 403
    assert (body["error"], body["message"]) == ("FORBIDDEN", "host not allowed")
    assert body["trace_id"] == response.headers["X-Trace-Id"]
    assert "evil.example" in caplog.text


def test_a_configured_host_is_answered() -> None:
    hosts = allowed_hosts_from_env({"MATHLAB_ALLOWED_HOSTS": " MathLab.lan , [fd00::1],"})

    assert hosts == ("mathlab.lan", "fd00::1")
    assert get(client(*hosts), "mathlab.lan:8000") == 200
    assert get(client(*hosts), "[fd00::1]:8000") == 200
    assert get(client(*hosts), "other.lan") == 403


@pytest.mark.parametrize("value", ["*", "http://mathlab.lan", "mathlab.lan:8000", "a b", "a::b::c"])
def test_an_unusable_entry_stops_the_start(value: str) -> None:
    with pytest.raises(ValueError, match="MATHLAB_ALLOWED_HOSTS"):
        allowed_hosts_from_env({"MATHLAB_ALLOWED_HOSTS": value})


def test_a_missing_header_is_refused() -> None:
    assert not host_allowed(None, frozenset(LOOPBACK_HOSTS))


@pytest.mark.parametrize(
    ("bind", "named"),
    [
        ("0.0.0.0", ()),
        ("::", ()),
        ("192.168.1.5", ("192.168.1.5",)),
        ("mathlab.lan", ("mathlab.lan",)),
        ("", ()),
    ],
)
def test_a_specific_bind_address_is_allowed(bind: str, named: tuple[str, ...]) -> None:
    assert bound_host(bind) == named


@pytest.mark.parametrize(
    ("host", "path", "status"),
    [
        ("localhost", "/api/v1/health", 200),
        ("localhost", "/api/v1/docs", 200),
        ("localhost", "/api/v1/nowhere", 404),
        ("localhost", "/api/v1/runs", 503),
        ("evil.example", "/api/v1/health", 403),
    ],
)
def test_every_response_carries_the_protective_headers(host: str, path: str, status: int) -> None:
    response = client().get(path, headers={"Host": host})

    assert response.status_code == status
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name] == value
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
