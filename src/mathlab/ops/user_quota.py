"""Quotas per user across all their runs (F-24.10; ARCH §21, UI §18.3).

``RunBudget`` limits a single run and its agents (F-24.06). A ``UserQuota`` limits what one
person may reserve over all runs they started: costs, tokens and compute time. A run start is
checked against the sum of the limits that person's earlier runs reserved in ``run.created``
plus the limits of the new run. Reserved limits bound the actual consumption from above, so the
quota holds even while runs are still executing and their consumption is unknown.

The explanations of a proof report are written after their run and are in no reservation. Their
actual consumption counts on top (F-13.14), and a user whose quota is used up gets none.

A resource the quota covers must be limited in the new run as well; a run without a cost limit
could spend an unbounded amount, so it is refused if the user has a cost quota. A refused start
appends ``run.start.rejected`` to the stream ``QUOTA_STREAM_ID`` and creates no run.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from mathlab.access import Principal
from mathlab.bus import ResearchEventBus
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    AgentStarted,
    AgentStatusChanged,
    RunCreated,
    RunStartRejected,
    UsageRecorded,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.settings import UserQuota
from mathlab.storage.events import EventDraft

QUOTA_STREAM_ID = UUID("6d617468-6c61-4200-8000-71756f746173")
"""Stream of the ``run.start.rejected`` audit events; it is no run."""

EVENT_TYPE = "run.start.rejected"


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
    """Sum the user's earlier runs reserved, plus what their reports consumed."""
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


REPORT_AGENT = "explanation"
"""Agent ID of the model calls a proof report makes."""


def report_usage(history: Iterable[EventEnvelope]) -> dict[Resource, float]:
    """What the explanations of the reports of one run consumed."""
    used: dict[Resource, float] = {"cost": 0.0, "tokens": 0.0, "runtime_seconds": 0.0}
    started: dict[UUID, datetime] = {}
    for event in history:
        if event.type not in {"agent.started", "agent.status.changed", "usage.recorded"}:
            continue
        payload = validate_payload(event)
        if getattr(payload, "agent_id", None) != REPORT_AGENT:
            continue
        if isinstance(payload, UsageRecorded):
            used["cost"] += payload.cost or 0.0
            used["tokens"] += (payload.input_tokens or 0) + (payload.output_tokens or 0)
        elif isinstance(payload, AgentStarted):
            started[payload.execution_id] = event.timestamp
        elif isinstance(payload, AgentStatusChanged) and payload.execution_id in started:
            begin = started.pop(payload.execution_id)
            used["runtime_seconds"] += (event.timestamp - begin).total_seconds()
    return used


def owner_usage(
    name: str, histories: Iterable[Sequence[EventEnvelope]]
) -> tuple[dict[UUID, RunCreated], dict[Resource, float]]:
    """The stored runs ``name`` started, and what the reports of those runs consumed."""
    runs: dict[UUID, RunCreated] = {}
    total: dict[Resource, float] = {}
    for history in histories:
        event = next((e for e in history if e.type == "run.created"), None)
        if event is None or event.payload.get("started_by") != name:
            continue
        runs[event.run_id] = RunCreated.model_validate_json(json.dumps(event.payload))
        for resource, value in report_usage(history).items():
            total[resource] = total.get(resource, 0.0) + value
    return runs, total


def quota_used_up(
    quota: UserQuota, runs: Iterable[RunCreated], used: Mapping[Resource, float]
) -> bool:
    """Whether reservations and report usage leave nothing of one limited resource."""
    found = list(runs)
    for resource, field in RESOURCES:
        limit: float | None = getattr(quota, field)
        if limit is None:
            continue
        reserved = float(sum(getattr(r, field) or 0 for r in found))
        if reserved + used.get(resource, 0.0) >= limit:
            return True
    return False


def check_user_quota(
    quota: UserQuota,
    earlier: Iterable[RunCreated],
    new: RunCreated,
    used: Mapping[Resource, float] | None = None,
) -> QuotaViolation | None:
    """The first resource ``new`` would exceed, or ``None`` if the start fits the quota."""
    runs = list(earlier)
    for resource, field in RESOURCES:
        limit: float | None = getattr(quota, field)
        if limit is None:
            continue
        reserved = float(sum(getattr(r, field) or 0 for r in runs))
        reserved += (used or {}).get(resource, 0.0)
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
    "owner_usage",
    "quota_used_up",
    "record_rejection",
    "report_usage",
]
