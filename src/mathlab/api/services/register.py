"""Reading the problem register from the stored events (F-14.27)."""

from collections.abc import Callable
from uuid import UUID

from mathlab.api.errors import ApiError, ErrorType
from mathlab.core.event import EventEnvelope
from mathlab.problems.problem_import import (
    PROBLEM_STREAM_ID,
)
from mathlab.problems.problem_targets import (
    NotATargetError,
    RegisteredStatement,
    UnknownProblemError,
    registered_statement,
)
from mathlab.storage.artifacts import ArtifactStore


class ProblemRegister:
    """Events and statements of the problem register."""

    def __init__(
        self,
        history: Callable[[UUID], list[EventEnvelope]] | None,
        artifacts: ArtifactStore,
    ) -> None:
        self._history = history
        self._artifacts = artifacts

    def events(self) -> list[EventEnvelope]:
        """Events of the problem register."""
        if self._history is None:
            raise ApiError(ErrorType.UNAVAILABLE, "run history not configured")
        return self._history(PROBLEM_STREAM_ID)

    def statement(self, register: list[EventEnvelope], problem_id: UUID) -> RegisteredStatement:
        try:
            return registered_statement(register, problem_id, self._artifacts)
        except UnknownProblemError as error:
            raise ApiError(ErrorType.NOT_FOUND, str(error)) from None
        except NotATargetError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None
