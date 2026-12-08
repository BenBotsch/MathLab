"""System configuration with versions and audit events (F-15.12, UI §2.1).

A configuration change saves a new profile version in the ``ProfileStore`` and appends
``configuration.changed`` to the stream ``CONFIGURATION_STREAM_ID``. Identical content returns
the existing version and writes no event. Runs reference the version they started with in
``run.created``, so a change applies only to runs started afterwards.

Secrets never enter a profile: keys of the inference parameters that name a secret are rejected,
credentials stay in the environment of the provider adapters (UI §2.1 "Secrets werden nie
angezeigt").
"""

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue

from mathlab.access import Principal
from mathlab.bus import ResearchEventBus
from mathlab.core.event_types import ConfigurationChanged
from mathlab.core.event_versions import current_version
from mathlab.core.profile import AgentProfile
from mathlab.storage.events import EventDraft
from mathlab.storage.profiles import ProfileStore, ProfileVersion

CONFIGURATION_STREAM_ID = UUID("6d617468-6c61-4200-8000-636f6e666967")
"""Stream of the ``configuration.changed`` audit events; it is no run."""

EVENT_TYPE = "configuration.changed"

SECRET_KEY_PARTS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "credential",
    "access_token",
    "auth_token",
    "private_key",
    "bearer",
)
"""Parts of a parameter key that mark a secret; compared case-insensitively."""


class SecretInConfigurationError(ValueError):
    """A configuration contains a key that names a secret."""


def secret_keys(value: JsonValue, path: str = "") -> list[str]:
    """Paths of all keys in ``value`` that name a secret, depth first."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else key
            normalized = key.lower().replace("-", "_")
            if any(part in normalized for part in SECRET_KEY_PARTS):
                found.append(here)
            found.extend(secret_keys(item, here))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(secret_keys(item, f"{path}[{index}]"))
    return found


def save_profile(
    store: ProfileStore,
    bus: ResearchEventBus,
    name: str,
    profile: AgentProfile,
    principal: Principal,
    now: datetime,
) -> tuple[ProfileVersion, bool]:
    """Save ``profile`` as the next version of ``name`` and audit the change.

    Returns:
        The stored version and whether it is new; only a new version writes an event.

    Raises:
        SecretInConfigurationError: If a parameter key names a secret.
        ValueError: If ``name`` is empty.
    """
    secrets = secret_keys(profile.parameters)
    if secrets:
        raise SecretInConfigurationError(
            f"secrets do not belong in a configuration: {', '.join(secrets)}"
        )
    history = store.versions(name)
    previous = history[-1].ref.version if history else None
    stored = store.save(name, profile, now)
    if stored.ref.version == previous:
        return stored, False
    payload = ConfigurationChanged(
        kind="PROFILE",
        name=name,
        version=stored.ref.version,
        content_hash=stored.ref.content_hash,
        previous_version=previous,
        changed_by=principal.name,
        changed_by_role=principal.role.value,
    )
    bus.append(
        EventDraft(
            event_id=uuid4(),
            timestamp=now,
            type=EVENT_TYPE,
            schema_version=current_version(EVENT_TYPE),
            run_id=CONFIGURATION_STREAM_ID,
            trace_id=uuid4(),
            payload=payload.model_dump(mode="json", exclude_none=True),
        )
    )
    return stored, True


__all__ = [
    "CONFIGURATION_STREAM_ID",
    "SecretInConfigurationError",
    "save_profile",
    "secret_keys",
]
