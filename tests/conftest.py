"""Shared test setup."""

from mathlab.api import app

# Starlette's test client sends ``Host: testserver``, the async one here ``test``. Set on import,
# because some test modules create their app at import time (F-24.13).
app.DEFAULT_ALLOWED_HOSTS = (*app.DEFAULT_ALLOWED_HOSTS, "testserver", "test")
