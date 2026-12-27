"""Importing problems and reviewing their statement (F-07.18, F-14.27)."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from mathlab.access import (
    Principal,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import (
    FidelityReviewRequest,
    ImportedProblem,
    ImportProblemRequest,
    ReviewedStatement,
)
from mathlab.api.services.register import ProblemRegister
from mathlab.bus import ResearchEventBus
from mathlab.core.fidelity import FidelityError
from mathlab.core.target import ConfirmedStatement
from mathlab.problems.problem_import import (
    PROBLEM_STREAM_ID,
    InputFormat,
    ProblemInput,
    import_problem,
)
from mathlab.problems.problem_targets import (
    confirmed_target,
    review_statement,
)
from mathlab.storage.artifacts import ArtifactStore


class ProblemImportService:
    """Problem import, fidelity review and the confirmed target."""

    def __init__(
        self,
        bus: ResearchEventBus,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        register: ProblemRegister,
    ) -> None:
        self._bus = bus
        self._artifacts = artifacts
        self._clock = clock
        self._register = register

    def import_problem(self, request: ImportProblemRequest, agent_id: str) -> ImportedProblem:
        """Archive the original and append ``problem.created`` written by ``agent_id``.

        Raises:
            ApiError: ``VALIDATION_ERROR`` if the input is invalid, e.g. Lean without text.
        """
        try:
            item = ProblemInput(
                format=InputFormat(request.format),
                content=request.content,
                title=request.title,
                informal_statement=request.informal_statement,
                source=request.source,
            )
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None
        imported = import_problem(
            item,
            self._artifacts,
            run_id=PROBLEM_STREAM_ID,
            trace_id=uuid4(),
            now=self._clock(),
        )
        draft = imported.draft.model_copy(update={"agent_id": agent_id})
        self._bus.append(draft)
        assert imported.problem.original is not None
        return ImportedProblem(
            problem_id=imported.problem.id,
            stream_id=PROBLEM_STREAM_ID,
            event_id=draft.event_id,
            original=imported.problem.original,
        )

    def review_problem(
        self, problem_id: UUID, request: FidelityReviewRequest, principal: Principal
    ) -> ReviewedStatement:
        """Record the fidelity review ``principal`` made of an imported Lean problem (F-14.27).

        Raises:
            ApiError: ``NOT_FOUND`` for an unknown problem, ``VALIDATION_ERROR`` if its original
                is no Lean theorem signature, the review is incomplete or a rejection states a
                scope or exceptions.
        """
        register = self._register.events()
        statement = self._register.statement(register, problem_id)
        try:
            review, drafts = review_statement(
                register,
                statement,
                reviewer=principal.name,
                checklist=request.checklist,
                notes=request.notes,
                now=self._clock(),
                scope=request.scope,
                exceptions=request.exceptions,
            )
        except ValueError as error:
            raise ApiError(ErrorType.VALIDATION_ERROR, str(error)) from None
        for draft in drafts:
            self._bus.append(draft)
        return ReviewedStatement(
            problem_id=problem_id,
            fidelity_review_id=review.id,
            approved=review.approved,
            statement_hash=statement.statement_hash,
            lean_code=statement.draft.lean_code,
        )

    def target(self, problem_id: UUID) -> tuple[ConfirmedStatement, str, str | None]:
        """Confirmed target, title and informal text of an imported problem.

        Raises:
            ApiError: As ``review_problem``, and ``CONFLICT`` without a valid approval.
        """
        register = self._register.events()
        statement = self._register.statement(register, problem_id)
        try:
            target = confirmed_target(register, statement)
        except FidelityError as error:
            raise ApiError(ErrorType.CONFLICT, f"problem {problem_id}: {error}") from None
        return target, statement.problem.title, statement.problem.informal_statement
