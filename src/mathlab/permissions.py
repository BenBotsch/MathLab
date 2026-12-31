"""Tool and write rights per agent role (F-24.02; ARCH §6.4, UI §7.3, §18.3).

Every agent role has an explicit list of event types it may write and tools it may call, each
tool with the parameter values it may use. :class:`~mathlab.orchestrator.AgentContext` checks
both before it lets a call through; a denied call raises :class:`PermissionDeniedError` and is
logged with the run's trace id. Only the ``VERIFICATION`` role writes verification results, so a
Tactic Generator cannot set ``VERIFIED`` (invariant "Kein VERIFIED ohne Prüfnachweis").
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

log = logging.getLogger(__name__)

VERIFICATION_WRITES = frozenset(
    {
        "proof.step.verified",
        "proof.expansion.checked",
        "lemma.verified",
        "proof.completed",
        "counterexample.checked",
    }
)
"""Event types that record a formal verification result."""


class AgentRole(StrEnum):
    """Roles with their own rights; ``GENERAL`` is the role of an agent that names none."""

    TACTIC_GENERATOR = "TACTIC_GENERATOR"
    VERIFICATION = "VERIFICATION"
    CRITIC = "CRITIC"
    EXPLANATION = "EXPLANATION"
    KNOWLEDGE = "KNOWLEDGE"
    SYMBOLIC = "SYMBOLIC"
    EXPERIMENTAL = "EXPERIMENTAL"
    CONJECTURE_GENERATOR = "CONJECTURE_GENERATOR"
    COUNTEREXAMPLE_GENERATOR = "COUNTEREXAMPLE_GENERATOR"
    RESEARCH = "RESEARCH"
    GENERAL = "GENERAL"


class Tool(StrEnum):
    """Tools an agent reaches through its injected engines."""

    MODEL_COMPLETE = "model.complete"
    LEAN_VERIFY = "lean.verify"
    SYMBOLIC_COMPUTE = "symbolic.compute"
    SMT_SOLVE = "smt.solve"
    SIMULATION_RUN = "simulation.run"


@dataclass(frozen=True)
class ToolGrant:
    """Permission for one tool; ``parameters`` limits named parameters to the given values."""

    tool: Tool
    parameters: Mapping[str, frozenset[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class RolePermissions:
    role: AgentRole
    events: frozenset[str]
    tools: tuple[ToolGrant, ...]

    def may_emit(self, event_type: str) -> bool:
        return event_type in self.events

    def may_call(self, tool: Tool, parameters: Mapping[str, str]) -> bool:
        for grant in self.tools:
            if grant.tool is tool and all(
                name in grant.parameters and value in grant.parameters[name]
                for name, value in parameters.items()
            ):
                return True
        return False


_AGENT_EVENTS = frozenset(
    {
        "proof.attempt.started",
        "proof.attempt.finished",
        "proof.branch.created",
        "proof.goal.created",
        "proof.goal.abandoned",
        "proof.expansion.created",
        "proof.node.assessed",
        "proof.relation.added",
        "proof.step.proposed",
        "proof.step.rejected",
        "lemma.discovered",
        "hypothesis.created",
        "counterexample.found",
        "symbolic.calculation.completed",
        "simulation.run.completed",
        "simulation.sample.received",
        "strategy.selected",
        "visualization.published",
    }
)

ROLE_PERMISSIONS: Mapping[AgentRole, RolePermissions] = {
    AgentRole.TACTIC_GENERATOR: RolePermissions(
        AgentRole.TACTIC_GENERATOR,
        frozenset(
            {
                "proof.attempt.started",
                "proof.attempt.finished",
                "proof.goal.created",
                "proof.step.proposed",
                "proof.step.rejected",
                "knowledge.experience.recalled",
            }
        ),
        (
            ToolGrant(Tool.MODEL_COMPLETE),
            ToolGrant(Tool.LEAN_VERIFY),
        ),
    ),
    AgentRole.VERIFICATION: RolePermissions(
        AgentRole.VERIFICATION,
        VERIFICATION_WRITES | {"proof.step.rejected"},
        (ToolGrant(Tool.LEAN_VERIFY, {"kind": frozenset({"STEP", "LEMMA"})}),),
    ),
    AgentRole.CRITIC: RolePermissions(
        AgentRole.CRITIC,
        frozenset({"proof.critique.reported"}),
        (ToolGrant(Tool.MODEL_COMPLETE),),
    ),
    AgentRole.EXPLANATION: RolePermissions(
        AgentRole.EXPLANATION,
        frozenset({"explanation.created"}),
        (ToolGrant(Tool.MODEL_COMPLETE),),
    ),
    AgentRole.KNOWLEDGE: RolePermissions(
        AgentRole.KNOWLEDGE, frozenset({"knowledge.retrieved", "strategy.selected"}), ()
    ),
    AgentRole.SYMBOLIC: RolePermissions(
        AgentRole.SYMBOLIC,
        frozenset(
            {"symbolic.calculation.completed", "counterexample.found", "visualization.published"}
        ),
        (ToolGrant(Tool.SYMBOLIC_COMPUTE), ToolGrant(Tool.SMT_SOLVE)),
    ),
    AgentRole.EXPERIMENTAL: RolePermissions(
        AgentRole.EXPERIMENTAL,
        frozenset(
            {
                "simulation.run.completed",
                "simulation.sample.received",
                "hypothesis.created",
                "counterexample.found",
                "visualization.published",
            }
        ),
        (ToolGrant(Tool.SIMULATION_RUN),),
    ),
    AgentRole.CONJECTURE_GENERATOR: RolePermissions(
        AgentRole.CONJECTURE_GENERATOR,
        frozenset({"hypothesis.created"}),
        (ToolGrant(Tool.MODEL_COMPLETE),),
    ),
    AgentRole.COUNTEREXAMPLE_GENERATOR: RolePermissions(
        AgentRole.COUNTEREXAMPLE_GENERATOR,
        frozenset(
            {
                "counterexample.found",
                "simulation.run.completed",
                "simulation.sample.received",
                "visualization.published",
            }
        ),
        (ToolGrant(Tool.SMT_SOLVE), ToolGrant(Tool.SIMULATION_RUN)),
    ),
    AgentRole.RESEARCH: RolePermissions(
        AgentRole.RESEARCH,
        frozenset({"research.plan.created"}),
        (ToolGrant(Tool.MODEL_COMPLETE),),
    ),
    AgentRole.GENERAL: RolePermissions(
        AgentRole.GENERAL,
        _AGENT_EVENTS,
        (
            ToolGrant(Tool.MODEL_COMPLETE),
            ToolGrant(Tool.LEAN_VERIFY),
            ToolGrant(Tool.SYMBOLIC_COMPUTE),
        ),
    ),
}


def tool_rights() -> dict[str, frozenset[str]]:
    """The tools each role may call, e.g. to validate a workflow (F-22.03)."""
    return {
        role.value: frozenset(grant.tool.value for grant in rights.tools)
        for role, rights in ROLE_PERMISSIONS.items()
    }


class PermissionDeniedError(PermissionError):
    """An agent role tried a write or tool call outside its rights."""

    def __init__(self, role: AgentRole, action: str) -> None:
        super().__init__(f"role {role} may not {action}")
        self.role = role
        self.action = action


def check_emit(role: AgentRole, agent_id: str, event_type: str) -> None:
    """Raise and log if ``role`` may not write ``event_type``."""
    if not ROLE_PERMISSIONS[role].may_emit(event_type):
        _deny(role, agent_id, f"write {event_type}")


def check_tool(
    role: AgentRole, agent_id: str, tool: Tool, parameters: Mapping[str, str] | None = None
) -> None:
    """Raise and log if ``role`` may not call ``tool`` with ``parameters``."""
    params = dict(parameters or {})
    if not ROLE_PERMISSIONS[role].may_call(tool, params):
        shown = ",".join(f"{k}={v}" for k, v in sorted(params.items()))
        _deny(role, agent_id, f"call {tool}({shown})")


def _deny(role: AgentRole, agent_id: str, action: str) -> None:
    log.warning("permission denied: agent %s with role %s may not %s", agent_id, role, action)
    raise PermissionDeniedError(role, action)


__all__ = [
    "ROLE_PERMISSIONS",
    "VERIFICATION_WRITES",
    "AgentRole",
    "PermissionDeniedError",
    "RolePermissions",
    "Tool",
    "ToolGrant",
    "check_emit",
    "check_tool",
]
