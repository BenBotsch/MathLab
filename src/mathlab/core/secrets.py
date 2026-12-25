"""Recognising and masking secrets in audit events and logs (UI §18.3; F-20.10, F-23.05).

Secrets never appear in events, prompts or logs (F-24.04). Two masks serve that rule:

* :func:`redact` replaces values whose *key* names a secret, e.g. ``api_key`` or
  ``access_token``, in nested parameters.
* :func:`secret_values` collects the *values* of secret-named environment variables, so a log
  formatter can mask them wherever they appear in a message.

Names are split at ``_``, ``-`` and ``.``; one part must match exactly, so ``max_tokens`` stays
readable. Connection URLs such as ``MATHLAB_DATABASE_URL`` can embed a password and count as
secrets too.
"""

from collections.abc import Iterable, Mapping
from typing import Any

REDACTED = "[REDACTED]"
"""Stand-in for a masked secret."""

_SECRET_PARTS = frozenset(
    {"secret", "secrets", "password", "passwd", "token", "credential", "credentials", "apikey"}
)
_SECRET_NAMES = frozenset({"api_key", "private_key", "authorization", "database_url"})
_MIN_SECRET_LENGTH = 4
"""Shorter values are not masked in text; they would hide ordinary words."""


def is_secret_name(name: str) -> bool:
    """Whether ``name`` denotes a secret, e.g. ``api_key``, ``GITHUB_TOKEN`` or ``password``."""
    normalised = name.lower().replace("-", "_").replace(".", "_")
    parts = normalised.split("_")
    if not _SECRET_PARTS.isdisjoint(parts):
        return True
    return any(normalised == n or normalised.endswith("_" + n) for n in _SECRET_NAMES)


def redact(value: Any) -> Any:
    """``value`` with every secret-named entry replaced by ``REDACTED``, recursively."""
    if isinstance(value, dict):
        return {k: REDACTED if is_secret_name(k) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def secret_values(env: Mapping[str, str]) -> frozenset[str]:
    """Values of the secret-named variables in ``env`` that are long enough to mask."""
    return frozenset(
        v for k, v in env.items() if is_secret_name(k) and len(v) >= _MIN_SECRET_LENGTH
    )


def mask(text: str, secrets: Iterable[str]) -> str:
    """``text`` with every occurrence of a secret replaced by ``REDACTED``; longest first."""
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    return text


__all__ = ["REDACTED", "is_secret_name", "mask", "redact", "secret_values"]
