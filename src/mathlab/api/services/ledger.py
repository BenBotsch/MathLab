"""Who started which run, and the user quota on it (F-24.10)."""

import json
from collections.abc import Callable, Iterable
from datetime import datetime
from uuid import UUID

from mathlab.access import (
    Principal,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.bus import ResearchEventBus
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    RunCreated,
)
from mathlab.ops.user_quota import (
    Resource,
    UserQuota,
    check_user_quota,
    owner_usage,
    record_rejection,
)


class RunLedger:
    """``run.created`` of the runs, from this process and from the store."""

    def __init__(
        self,
        bus: ResearchEventBus,
        clock: Callable[[], datetime],
        history: Callable[[UUID], list[EventEnvelope]] | None,
        run_ids: Callable[[], Iterable[UUID]] | None,
        user_quota: Callable[[Principal], UserQuota | None] | None,
    ) -> None:
        self._bus = bus
        self._clock = clock
        self._history = history
        self._run_ids = run_ids
        self._user_quota = user_quota
        self.created: dict[UUID, RunCreated] = {}
        """``run.created`` of every run started here, also while it is being stored."""

    def _owned(self, name: str) -> tuple[list[RunCreated], dict[Resource, float]]:
        """``run.created`` of every run ``name`` started, and what their reports consumed."""
        stored: dict[UUID, RunCreated] = {}
        used: dict[Resource, float] = {}
        if self._run_ids is not None and self._history is not None:
            stored, used = owner_usage(name, map(self._history, self._run_ids()))
        started = {i: c for i, c in self.created.items() if c.started_by == name}
        return list((stored | started).values()), used

    def run_created(self, run_id: UUID) -> RunCreated | None:
        """``run.created`` of ``run_id``; ``None`` if unknown."""
        created = self.created.get(run_id)
        if created is not None or self._history is None:
            return created
        event = next((e for e in self._history(run_id) if e.type == "run.created"), None)
        return None if event is None else RunCreated.model_validate_json(json.dumps(event.payload))

    def check_quota(self, principal: Principal | None, created: RunCreated) -> None:
        """Refuse and audit a start that would exceed the user quota (F-24.10).

        Raises:
            ApiError: ``FORBIDDEN`` with the resource and the reserved amounts.
        """
        if principal is None or self._user_quota is None:
            return
        quota = self._user_quota(principal)
        if quota is None:
            return
        runs, used = self._owned(principal.name)
        violation = check_user_quota(quota, runs, created, used)
        if violation is None:
            return
        record_rejection(self._bus, principal, created.title, violation, self._clock())
        raise ApiError(ErrorType.FORBIDDEN, violation.reason)

    def forget_ended(self, run_id: UUID) -> None:
        """Drop the entry of an ended run if the store holds its ``run.created``."""
        # With a store the user quota reads ended runs from their stored run.created; without
        # one the compact entry stays, otherwise ended runs would no longer count against it.
        if self._run_ids is not None and self._history is not None:
            self.created.pop(run_id, None)
