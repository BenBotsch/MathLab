"""The server delivers the built web client next to the API (F-14.30)."""

import json
import logging
import mimetypes
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mathlab.api.app import API_PREFIX, create_app
from mathlab.api.hosts import SECURITY_HEADERS
from mathlab.api.ui import mount_ui
from mathlab.problems.golden import REPO_ROOT
from mathlab.server import WEB_DIST

INDEX = "<!doctype html><title>MathLab</title>"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    build = tmp_path / "dist"
    (build / "assets").mkdir(parents=True)
    (build / "index.html").write_text(INDEX, encoding="utf-8")
    (build / "assets" / "index.js").write_text("export {};", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the build", encoding="utf-8")
    return build


def client(dist: Path) -> TestClient:
    app = create_app()
    mount_ui(app, dist)
    return TestClient(app)


def test_the_client_and_the_api_share_the_origin(dist: Path) -> None:
    with client(dist) as http:
        page = http.get("/")
        assert page.status_code == 200
        assert page.text == INDEX
        assert page.headers["content-type"].startswith("text/html")
        assert page.headers["cache-control"] == "no-cache"
        assert http.get(f"{API_PREFIX}/health").json()["status"] == "ok"


def test_the_files_carry_the_protective_headers(dist: Path) -> None:
    with client(dist) as http:
        for path in ("/", "/assets/index.js"):
            response = http.get(path)
            for name, value in SECURITY_HEADERS.items():
                assert response.headers[name] == value


def test_scripts_are_typed_even_if_the_system_says_otherwise(dist: Path) -> None:
    mimetypes.add_type("text/plain", ".js")  # as a Windows registry entry does
    with client(dist) as http:
        response = http.get("/assets/index.js")
    assert response.headers["content-type"].startswith("text/javascript")


def test_only_the_host_check_decides_who_gets_the_client(dist: Path) -> None:
    with client(dist) as http:
        assert http.get("/", headers={"host": "evil.example"}).status_code == 403


@pytest.mark.parametrize(
    "path",
    ["/missing.js", "/%2e%2e/secret.txt", "/..%5csecret.txt", "/a%3C%3E", "/" + "a" * 5000],
    ids=["missing", "dot-dot", "backslash", "invalid-name", "long-name"],
)
def test_nothing_outside_the_build_is_served(dist: Path, path: str) -> None:
    with client(dist) as http:
        response = http.get(path)
    assert response.status_code == 404
    assert response.json()["error"] == "NOT_FOUND"
    assert "outside the build" not in response.text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api"),
        ("GET", "/api/v1/unknown"),
        ("POST", f"{API_PREFIX}/health"),
        ("GET", f"{API_PREFIX}/health/"),
    ],
)
def test_the_api_routes_as_it_does_without_a_client(dist: Path, method: str, path: str) -> None:
    with client(dist) as http, TestClient(create_app()) as bare:
        served = http.request(method, path, follow_redirects=False)
        expected = bare.request(method, path, follow_redirects=False)
    assert served.status_code == expected.status_code
    assert served.headers.get("location") == expected.headers.get("location")


def test_without_a_build_only_a_hint_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    missing = tmp_path / "dist"
    with caplog.at_level(logging.WARNING, logger="mathlab.api.ui"), client(missing) as http:
        assert http.get("/").status_code == 404
        assert http.get(f"{API_PREFIX}/health").status_code == 200
    assert "pnpm build" in caplog.text
    assert str(missing) in caplog.text


def test_the_backend_image_builds_the_client_where_the_server_looks() -> None:
    dockerfile = (REPO_ROOT / "docker" / "backend.Dockerfile").read_text(encoding="utf-8")
    package = json.loads((REPO_ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    target = WEB_DIST.relative_to(REPO_ROOT).as_posix()

    assert f"COPY --from=web /web/dist {target}\n" in dockerfile
    assert set(re.findall(r"pnpm@[\d.]+", dockerfile)) == {package["packageManager"]}
