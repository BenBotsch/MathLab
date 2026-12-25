"""The one form host names and addresses are compared in (F-24.13)."""

import ipaddress
import re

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
