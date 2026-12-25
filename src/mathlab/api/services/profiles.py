"""The configured profile and its versions (F-15.12)."""

from collections.abc import Callable
from datetime import datetime

from mathlab.access import (
    Principal,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.bus import ResearchEventBus
from mathlab.configuration import save_profile
from mathlab.core.profile import AgentProfile, ProfileRef
from mathlab.storage.profiles import ProfileStore, ProfileVersion


class ProfileService:
    """Reads and saves the profile that new runs reference."""

    def __init__(
        self,
        bus: ResearchEventBus,
        clock: Callable[[], datetime],
        profile: ProfileRef | None,
        profiles: tuple[ProfileStore, str] | None,
    ) -> None:
        self._bus = bus
        self._clock = clock
        self._profile = profile
        self.profiles = profiles
        """Store and name of the configured profile; the configuration endpoints use it."""

    def current_profile(self) -> ProfileRef | None:
        """The profile version a run started now references (F-15.12)."""
        if self.profiles is None:
            return self._profile
        store, name = self.profiles
        versions = store.versions(name)
        return versions[-1].ref if versions else self._profile

    def save_profile(
        self, name: str, profile: AgentProfile, principal: Principal
    ) -> tuple[ProfileVersion, bool]:
        """Save a new configuration version with its audit event (F-15.12).

        Raises:
            ApiError: ``UNAVAILABLE`` without a profile store, ``VALIDATION_ERROR`` if the
                profile contains a secret.
        """
        store = self.profile_store()
        try:
            return save_profile(store, self._bus, name, profile, principal, self._clock())
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None

    def profile_store(self) -> ProfileStore:
        """The configured profile store.

        Raises:
            ApiError: ``UNAVAILABLE`` if none is configured.
        """
        if self.profiles is None:
            raise ApiError(ErrorType.UNAVAILABLE, "profile store not configured")
        return self.profiles[0]
