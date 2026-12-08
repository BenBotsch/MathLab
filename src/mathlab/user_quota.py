"""Quotas per user across all their runs (F-24.10; ARCH §21, UI §18.3).

``RunBudget`` limits a single run and its agents (F-24.06). A ``UserQuota`` limits what one
person may reserve over all runs they started: costs, tokens and compute time. A run start is
checked against the sum of the limits that person's earlier runs reserved in ``run.created``
plus the limits of the new run. Reserved limits bound the actual consumption from above, so the
quota holds even while runs are still executing and their consumption is unknown.

A resource the quota covers must be limited in the new run as well; a run without a cost limit
could spend an unbounded amount, so it is refused if the user has a cost quota. A refused start
appends ``run.start.rejected`` to the stream ``QUOTA_STREAM_ID`` and creates no run.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from mathlab.access import Principal
from mathlab.bus import ResearchEventBus
from mathlab.core.event_types import RunCreated, RunStartRejected
from mathlab.core.event_versions import current_version
from mathlab.storage.events import EventDraft

QUOTA_STREAM_ID = UUID("6d617468-6c61-4200-8000-71756f746173")
"""Stream of the ``run.start.rejected`` audit events; it is no run."""

EVENT_TYPE = "run.start.rejected"


@dataclass(frozen=True)
class UserQuota:
    """Upper bounds one person may reserve over all their runs; ``None`` is unlimited."""

    max_cost: float | None = None
    max_tokens: int | None = None
    max_runtime_seconds: int | None = None
    """Compute time as the sum of the runs' wall-clock limits."""


Resource = Literal["cost", "tokens", "runtime_seconds"]

RESOURCES: tuple[tuple[Resource, str], ...] = (
    ("cost", "max_cost"),
    ("tokens", "max_tokens"),
    ("runtime_seconds", "max_runtime_seconds"),
)
"""Resource name in ``run.start.rejected`` and the field in ``UserQuota`` and ``RunCreated``."""


@dataclass(frozen=True)
class QuotaViolation:
    """The resource a run start would exceed."""

    resource: Resource
    limit: float
    reserved: float
    """Sum the user's earlier runs reserved."""
    requested: float | None
    """Limit of the new run; ``None`` if it sets none for a resource the quota covers."""

    @property
    def reason(self) -> str:
        if self.requested is None:
            return f"the user quota limits {self.resource}, so the run must limit it too"
        return (
            f"user quota for {self.resource} is {self.limit:g}; earlier runs reserve"
            f" {self.reserved:g}, this run asks for {self.requested:g}"
        )


def check_user_quota(
    quota: UserQuota, earlier: Iterable[RunCreated], new: RunCreated
) -> QuotaViolation | None:
    """The first resource ``new`` would exceed, or ``None`` if the start fits the quota."""
    runs = list(earlier)
    for resource, field in RESOURCES:
        limit: float | None = getattr(quota, field)
        if limit is None:
            continue
        reserved = float(sum(getattr(r, field) or 0 for r in runs))
        requested: float | None = getattr(new, field)
        if requested is None or reserved + requested > limit:
            return QuotaViolation(resource, limit, reserved, requested)
    return None


def record_rejection(
    bus: ResearchEventBus,
    principal: Principal,
    title: str,
    violation: QuotaViolation,
    now: datetime,
) -> UUID:
    """Append ``run.start.rejected`` for the refused start; returns the event id."""
    payload = RunStartRejected(
        title=title,
        resource=violation.resource,
        limit=violation.limit,
        reserved=violation.reserved,
        requested=violation.requested,
        reason=violation.reason,
        started_by=principal.name,
        started_by_role=principal.role.value,
    )
    event_id = uuid4()
    bus.append(
        EventDraft(
            event_id=event_id,
            timestamp=now,
            type=EVENT_TYPE,
            schema_version=current_version(EVENT_TYPE),
            run_id=QUOTA_STREAM_ID,
            trace_id=uuid4(),
            payload=payload.model_dump(mode="json", exclude_none=True),
        )
    )
    return event_id


__all__ = [
    "QUOTA_STREAM_ID",
    "QuotaViolation",
    "UserQuota",
    "check_user_quota",
    "record_rejection",
]
