"""Which ``Host`` headers the API answers, and its protective response headers (F-24.13).

The API has no login and listens on loopback. A web page can still reach it by letting its own
domain resolve to 127.0.0.1 (DNS rebinding); the browser then sends that domain as ``Host``.
Only listed names are answered, whatever the port.
"""

import ipaddress
import re
from collections.abc import Mapping

ALLOWED_HOSTS_ENV = "MATHLAB_ALLOWED_HOSTS"
LOOPBACK_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1", "::1")

# Only the framing rule: a ``default-src`` would break the API's own docs page.
SECURITY_HEADERS: Mapping[str, str] = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

_HOST_HEADER = re.compile(r"(?:\[(?P<v6>[^\]]*)\]|(?P<name>[^:\[\]]*))(?::[0-9]*)?")
_HOST_NAME = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*")


def normalize_host(host: str) -> str:
    """A host name or address in the form the list is compared in.

    Raises:
        ValueError: If ``host`` is not one plain name or address, e.g. has a port or scheme.
    """
    value = host.strip().lower().removeprefix("[").removesuffix("]")
    if ":" in value:
        return ipaddress.IPv6Address(value).compressed
    value = value.removesuffix(".")
    if _HOST_NAME.fullmatch(value) is None:
        raise ValueError(f"not a host name or address: {host!r}")
    return value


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


def allowed_hosts_from_env(env: Mapping[str, str]) -> tuple[str, ...]:
    """Hosts answered besides loopback, comma separated in ``MATHLAB_ALLOWED_HOSTS``.

    Raises:
        ValueError: If an entry is not a plain host; a typo must not pass unnoticed.
    """
    entries = [e for e in env.get(ALLOWED_HOSTS_ENV, "").split(",") if e.strip()]
    try:
        return tuple(normalize_host(e) for e in entries)
    except ValueError as error:
        raise ValueError(f"{ALLOWED_HOSTS_ENV}: {error}") from None
