"""Roles and rights of people (F-24.03; UI §18.3, §2.1).

Rights cover starting, controlling and stopping runs, budget changes, tool rights and system
configuration. M1 serves a single local user: :data:`LOCAL_PROFILE` holds the ``ADMIN`` role,
and every command and run start still goes through :func:`authorize`, so a multi-user setup only
has to supply another :class:`Principal`.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

log = logging.getLogger(__name__)


class Right(StrEnum):
    RUN_START = "RUN_START"
    RUN_CONTROL = "RUN_CONTROL"
    """Pause and resume."""
    RUN_STOP = "RUN_STOP"
    BUDGET_CHANGE = "BUDGET_CHANGE"
    TOOL_RIGHTS = "TOOL_RIGHTS"
    CONFIGURATION = "CONFIGURATION"


class HumanRole(StrEnum):
    ADMIN = "ADMIN"
    """All rights, including tool rights and configuration."""
    RESEARCHER = "RESEARCHER"
    """Starts, controls and stops runs and changes their budget."""
    OBSERVER = "OBSERVER"
    """Reads only."""


ROLE_RIGHTS: Mapping[HumanRole, frozenset[Right]] = {
    HumanRole.ADMIN: frozenset(Right),
    HumanRole.RESEARCHER: frozenset(
        {Right.RUN_START, Right.RUN_CONTROL, Right.RUN_STOP, Right.BUDGET_CHANGE}
    ),
    HumanRole.OBSERVER: frozenset(),
}

COMMAND_RIGHTS: Mapping[str, Right] = {
    "run.pause": Right.RUN_CONTROL,
    "run.resume": Right.RUN_CONTROL,
    "run.stop": Right.RUN_STOP,
}
"""Right each command type needs; a command type without an entry is never allowed."""


@dataclass(frozen=True)
class Principal:
    """The person on whose behalf a request runs."""

    name: str
    role: HumanRole


LOCAL_PROFILE = Principal(name="local", role=HumanRole.ADMIN)
"""Single-user profile of M1."""


class AccessDeniedError(PermissionError):
    def __init__(self, principal: Principal, action: str) -> None:
        super().__init__(f"role {principal.role} may not {action}")
        self.principal = principal
        self.action = action


def authorize(principal: Principal, right: Right) -> None:
    """Raise and log if ``principal`` lacks ``right``."""
    if right not in ROLE_RIGHTS[principal.role]:
        log.warning("access denied: %s (%s) lacks %s", principal.name, principal.role, right)
        raise AccessDeniedError(principal, f"use {right}")


def authorize_command(principal: Principal, command_type: str) -> None:
    """Check the right of ``command_type``; an unmapped command type is denied."""
    right = COMMAND_RIGHTS.get(command_type)
    if right is None:
        log.warning("access denied: no right is defined for command %s", command_type)
        raise AccessDeniedError(principal, f"send {command_type}")
    authorize(principal, right)


__all__ = [
    "COMMAND_RIGHTS",
    "LOCAL_PROFILE",
    "ROLE_RIGHTS",
    "AccessDeniedError",
    "HumanRole",
    "Principal",
    "Right",
    "authorize",
    "authorize_command",
]
