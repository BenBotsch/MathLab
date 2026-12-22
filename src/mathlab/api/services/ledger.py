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
from mathlab.ops.user_quota import UserQuota, check_user_quota, record_rejection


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

    def _runs_of(self, name: str) -> list[RunCreated]:
        """``run.created`` of every run ``name`` started, stored or started here."""
        found = dict(self.created)
        if self._run_ids is not None and self._history is not None:
            for run_id in self._run_ids():
                if run_id in found:
                    continue
                created = next((e for e in self._history(run_id) if e.type == "run.created"), None)
                if created is not None:
                    found[run_id] = RunCreated.model_validate_json(json.dumps(created.payload))
        return [c for c in found.values() if c.started_by == name]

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
        violation = check_user_quota(quota, self._runs_of(principal.name), created)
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
