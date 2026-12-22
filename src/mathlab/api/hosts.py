"""Which ``Host`` headers the API answers, and its protective response headers (F-24.13).

The API has no login and listens on loopback. A web page can still reach it by letting its own
domain resolve to 127.0.0.1 (DNS rebinding); the browser then sends that domain as ``Host``.
Only listed names are answered, whatever the port.
"""

import re
from collections.abc import Mapping

from mathlab.core import settings
from mathlab.core.hosts import normalize_host

ALLOWED_HOSTS_ENV = settings.ALLOWED_HOSTS_ENV
allowed_hosts_from_env = settings.allowed_hosts
LOOPBACK_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1", "::1")

# Only the framing rule: a ``default-src`` would break the API's own docs page.
SECURITY_HEADERS: Mapping[str, str] = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

_HOST_HEADER = re.compile(r"(?:\[(?P<v6>[^\]]*)\]|(?P<name>[^:\[\]]*))(?::[0-9]*)?")


def host_allowed(header: str | None, allowed: frozenset[str]) -> bool:
    """Whether the ``Host`` header names one of the normalized ``allowed`` hosts."""
    match = None if header is None else _HOST_HEADER.fullmatch(header)
    if match is None:
        return False
    try:
        host = normalize_host(match["v6"] if match["v6"] is not None else match["name"])
    except ValueError:
        return False
    return host in allowed


__all__ = [
    "ALLOWED_HOSTS_ENV",
    "LOOPBACK_HOSTS",
    "SECURITY_HEADERS",
    "allowed_hosts_from_env",
    "host_allowed",
    "normalize_host",
]
