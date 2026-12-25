"""The built web client, served by the API on its own origin (F-14.30).

The client addresses its views by the URL hash, so only the files of the build are served and no
path has to fall back to ``index.html``. Paths below ``/api`` never reach the files: the routing
of the API, including its 404 and 405 answers, is the same with and without a build.
"""

import logging
import mimetypes
import os
from pathlib import Path

from fastapi import FastAPI
from starlette.responses import Response
from starlette.routing import Match, Mount
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# Windows takes these from the registry, where ``.js`` may be ``text/plain``. With ``nosniff``
# the browser would then refuse to run the client.
_MIME_TYPES = {
    ".css": "text/css",
    ".js": "text/javascript",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}

log = logging.getLogger(__name__)


class _UiFiles(StaticFiles):
    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        try:
            return super().lookup_path(path)
        except PermissionError:
            raise  # answered with 401 by StaticFiles
        except OSError:
            return "", None  # Windows rejects names such as ``a<>``: no such file, not a 500

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        # The page names the hashed assets of its build; a cached one would miss after a rebuild.
        if Path(full_path).suffix == ".html":
            response.headers["Cache-Control"] = "no-cache"
        return response


class _UiMount(Mount):
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        path: str = scope.get("path", "")
        if path == "/api" or path.startswith("/api/"):
            return Match.NONE, {}
        return super().matches(scope)


def mount_ui(app: FastAPI, dist: Path) -> None:
    """Serve the web client built into ``dist`` at ``/``; without a build only log a hint.

    Call it after all API routes are registered.
    """
    if not (dist / "index.html").is_file():
        log.warning(
            "no web client in %s, serving the API only; run `pnpm build` in web/ and restart", dist
        )
        return
    for suffix, media_type in _MIME_TYPES.items():
        mimetypes.add_type(media_type, suffix)
    app.router.routes.append(_UiMount("/", app=_UiFiles(directory=dist, html=True), name="ui"))


__all__ = ["mount_ui"]
