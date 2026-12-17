"""Versions of the event payload schemas and their migration (UI §16.2; F-02.09).

Every event carries the ``schema_version`` of its payload. Events are append-only, so a stored
event keeps the version it was written with forever; readers migrate it on the fly
(*upcasting*) before they validate it against the current payload schema. The stored event is
never rewritten.

Rules for a change of a payload schema in ``mathlab.core.event_types``:

* Compatible changes keep the version: a new optional field with a default, a new enum value,
  a wider type, a constraint removed. Every stored payload stays valid as it is.
* Incompatible changes raise the version by one and register an upcaster from the previous
  version: a new required field, a renamed or removed field, a narrowed type, a removed enum
  value. The upcaster turns a payload of version ``n`` into a valid payload of version ``n + 1``
  and depends only on the payload, so a replay stays deterministic.
* A version is never lowered and an upcaster is never removed, because events of every version
  remain in the store.

Writers set ``schema_version=current_version(type)``; the event store refuses any other value.
The schema gate (``mathlab.api.schema_compat``) accepts an incompatible change of
``schemas/events/<type>.schema.json`` only together with a higher ``x-schema-version``, and a
test checks that every version step has an upcaster.

At the moment every event type is at version 1, so there are no upcasters yet.
"""

from collections.abc import Callable

from mathlab.core.primitives import JsonObject

Upcaster = Callable[[JsonObject], JsonObject]
"""Turns a payload of version ``n`` into one of version ``n + 1``."""

SCHEMA_VERSIONS: dict[str, int] = {}
"""Current payload version of each event type whose version is above 1."""

UPCASTERS: dict[tuple[str, int], Upcaster] = {}
"""``(event type, n)`` to the upcaster from version ``n`` to ``n + 1``."""

SCHEMA_VERSION_KEY = "x-schema-version"
"""Key of the payload version in the checked-in event schemas."""


class UnsupportedSchemaVersionError(ValueError):
    """The event has a payload version this code cannot read."""


def current_version(event_type: str) -> int:
    """The payload version writers use for ``event_type``."""
    return SCHEMA_VERSIONS.get(event_type, 1)


def upcast(event_type: str, version: int, payload: JsonObject) -> JsonObject:
    """``payload`` of ``version`` migrated to the current version of ``event_type``.

    Raises:
        UnsupportedSchemaVersionError: If ``version`` is newer than the current version, for
            example an event written by a newer release, or an upcaster is missing.
    """
    current = current_version(event_type)
    if version > current:
        raise UnsupportedSchemaVersionError(
            f"{event_type} schema_version {version} is newer than the supported {current}"
        )
    while version < current:
        step = UPCASTERS.get((event_type, version))
        if step is None:
            raise UnsupportedSchemaVersionError(
                f"no upcaster for {event_type} from schema_version {version}"
            )
        payload = step(payload)
        version += 1
    return payload


def missing_upcasters() -> list[str]:
    """Version steps without an upcaster; empty if every old version can be read."""
    return [
        f"{event_type} {n} -> {n + 1}"
        for event_type, current in sorted(SCHEMA_VERSIONS.items())
        for n in range(1, current)
        if (event_type, n) not in UPCASTERS
    ]


__all__ = [
    "SCHEMA_VERSIONS",
    "SCHEMA_VERSION_KEY",
    "UPCASTERS",
    "UnsupportedSchemaVersionError",
    "Upcaster",
    "current_version",
    "missing_upcasters",
    "upcast",
]
