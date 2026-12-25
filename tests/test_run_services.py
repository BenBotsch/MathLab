"""The services behind the run endpoints, each used without the HTTP layer (F-26.07)."""

import asyncio
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from mathlab.access import HumanRole, Principal
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import (
    FidelityReviewRequest,
    ForkRunRequest,
    GoldenSuiteRequest,
    ImportProblemRequest,
    ImportSectionRequest,
    ImportSourceRequest,
    ProposalRequest,
    StartRunRequest,
)
from mathlab.api.services.checkers import RunCheckers
from mathlab.api.services.computations import (
    CONJECTURE_AGENT,
    EXPERIMENTAL_AGENT,
    ComputationPlanner,
)
from mathlab.api.services.golden_suite import GoldenSuiteService
from mathlab.api.services.ledger import RunLedger
from mathlab.api.services.problem_imports import ProblemImportService
from mathlab.api.services.profiles import ProfileService
from mathlab.api.services.register import ProblemRegister
from mathlab.api.services.source_imports import SourceImportService
from mathlab.api.studies import CalculationStudy
from mathlab.benchmarks.golden_suite import confirm_task
from mathlab.bus import ResearchEventBus
from mathlab.core.contracts import SimulationEngine
from mathlab.core.event_types import RunCreated
from mathlab.core.fidelity import FidelityItem
from mathlab.core.profile import AgentProfile
from mathlab.core.run import OperatingMode
from mathlab.core.status import VerificationStatus
from mathlab.model_adapter import FakeModelAdapter
from mathlab.ops.user_quota import UserQuota
from mathlab.problems.golden import GoldenTask, load_golden
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.profiles import InMemoryProfileStore
from test_api_runs import ODD_SUM, REPLIES, StoreWithRunIds, system
from test_golden_suite import SorryRejecting
from test_problem_runs import APPROVAL, LEAN
from test_tactic_generator import NOW

PERSON = Principal(name="tester", role=HumanRole.ADMIN)
PAPER = "# Sums\n\n## Zero\n\nAdding zero changes nothing.\n"


def model(task: GoldenTask | None) -> FakeModelAdapter:
    assert task is not None
    return FakeModelAdapter(REPLIES[task.id])


class Register:
    """The problem register of one event store, with the services that write it."""

    def __init__(self, tmp_path: Path) -> None:
        self.store = StoreWithRunIds()
        self.bus = ResearchEventBus(self.store)
        self.artifacts = FileSystemArtifactStore(tmp_path / "artifacts")
        register = ProblemRegister(self.store.read, self.artifacts)
        self.register = register
        self.problems = ProblemImportService(self.bus, self.artifacts, lambda: NOW, register)
        self.sources = SourceImportService(self.bus, self.artifacts, lambda: NOW, register)


def refused(error: pytest.ExceptionInfo[ApiError]) -> ErrorType:
    return error.value.error


def test_register_needs_the_history_and_knows_no_unknown_problem(tmp_path: Path) -> None:
    artifacts = FileSystemArtifactStore(tmp_path)
    with pytest.raises(ApiError) as error:
        ProblemRegister(None, artifacts).events()
    assert refused(error) is ErrorType.UNAVAILABLE
    with pytest.raises(ApiError) as error:
        ProblemRegister(lambda run_id: [], artifacts).statement([], uuid4())
    assert refused(error) is ErrorType.NOT_FOUND


def test_problem_import_has_a_target_only_after_a_review(tmp_path: Path) -> None:
    register = Register(tmp_path)
    imported = register.problems.import_problem(ImportProblemRequest(**LEAN), "outside")
    with pytest.raises(ApiError) as error:
        register.problems.target(imported.problem_id)
    assert refused(error) is ErrorType.CONFLICT

    reviewed = register.problems.review_problem(
        imported.problem_id, FidelityReviewRequest(**APPROVAL), PERSON
    )
    target, title, _ = register.problems.target(imported.problem_id)

    assert reviewed.approved and set(APPROVAL["checklist"]) == {i.value for i in FidelityItem}
    assert (target.statement_hash, title) == (reviewed.statement_hash, LEAN["title"])


def test_source_import_shows_sections_and_makes_a_problem(tmp_path: Path) -> None:
    register = Register(tmp_path)
    request = ImportSourceRequest(
        kind="PAPER", title="Sums", content=PAPER, media_type="text/markdown"
    )
    document = register.sources.import_source(request, "outside")

    async def scenario() -> tuple[object, str]:
        detail = await register.sources.source_detail(document.source_id)
        assert detail.sections
        section = ImportSectionRequest(section=detail.sections[-1].index)
        problem = await register.sources.import_section(document.source_id, section, "outside")
        return detail.title, problem.source

    title, source = asyncio.run(scenario())
    assert title == "Sums" and str(document.source_id) in source
    with pytest.raises(ApiError) as error:
        asyncio.run(register.sources.source_detail(uuid4()))
    assert refused(error) is ErrorType.NOT_FOUND


def test_profile_service_references_the_latest_saved_version(tmp_path: Path) -> None:
    bus = ResearchEventBus(StoreWithRunIds())
    service = ProfileService(bus, lambda: NOW, None, (InMemoryProfileStore(), "default"))
    assert service.current_profile() is None
    profile = AgentProfile(provider="local", model="m", model_version="1")

    version, created = service.save_profile("default", profile, PERSON)

    assert created and service.current_profile() == version.ref
    with pytest.raises(ApiError) as error:
        ProfileService(bus, lambda: NOW, None, None).profile_store()
    assert refused(error) is ErrorType.UNAVAILABLE


def reserving(seconds: int) -> RunCreated:
    """``run.created`` of a run ``PERSON`` started with a time limit of ``seconds``."""
    return RunCreated(
        problem_id=uuid4(),
        title="t",
        mode=OperatingMode.BLIND_REDISCOVERY,
        max_model_calls=1,
        max_runtime_seconds=seconds,
        statement_id=uuid4(),
        statement_hash="hash",
        lean_code="theorem t : True",
        started_by=PERSON.name,
    )


def quota(principal: Principal) -> UserQuota:
    return UserQuota(max_runtime_seconds=100)


def test_ledger_counts_stored_runs_against_the_user_quota(tmp_path: Path) -> None:
    _, _, runs, _, _ = system(tmp_path, model=lambda task: None)

    async def scenario() -> StoreWithRunIds:
        store, _, earlier, _, _ = system(tmp_path, model=lambda task: None)
        started = await earlier.starter.start(
            StartRunRequest(golden_task_id=ODD_SUM, proposals_only=True, runtime_seconds=60),
            principal=PERSON,
        )
        await earlier.executor.close()
        assert started.run_id in store.run_ids()
        return store

    store = asyncio.run(scenario())
    ledger = RunLedger(runs.executor._bus, lambda: NOW, store.read, store.run_ids, quota)
    ledger.check_quota(PERSON, reserving(40))

    with pytest.raises(ApiError) as error:
        ledger.check_quota(PERSON, reserving(41))

    assert refused(error) is ErrorType.FORBIDDEN


@pytest.mark.parametrize("stored", [True, False])
def test_ledger_forgets_an_ended_run_only_if_a_store_holds_it(stored: bool) -> None:
    store = StoreWithRunIds()
    ledger = RunLedger(
        ResearchEventBus(store),
        lambda: NOW,
        store.read if stored else None,
        store.run_ids if stored else None,
        quota,
    )
    run_id, created = uuid4(), reserving(60)
    ledger.created[run_id] = created

    ledger.forget_ended(run_id)

    assert ledger.run_created(run_id) == (None if stored else created)


def planner(tmp_path: Path, numeric: object = None) -> ComputationPlanner:
    """Planning only hands the engines to the agents, so a placeholder is enough."""
    artifacts = FileSystemArtifactStore(tmp_path)
    engine = cast(SimulationEngine | None, numeric)
    return ComputationPlanner(model, "replay", artifacts, lambda: NOW, None, engine)


def golden(task_id: str) -> GoldenTask:
    return next(t for t in load_golden().tasks if t.id == task_id)


def test_computation_planner_adds_nothing_without_engines(tmp_path: Path) -> None:
    task = golden("g01")

    planned = planner(tmp_path).plan(task.id, confirm_task(task, NOW), 60, task, ask_model=False)

    assert planned == ({}, [])


def test_computation_planner_gives_each_agent_half_the_run_time(tmp_path: Path) -> None:
    task = golden("g01")
    plan = planner(tmp_path, numeric=object()).plan

    agents, tasks = plan(task.id, confirm_task(task, NOW), 60, task, ask_model=False)

    assert set(agents) == {EXPERIMENTAL_AGENT, CONJECTURE_AGENT}
    assert [t.agent_id for t in tasks] == [EXPERIMENTAL_AGENT, CONJECTURE_AGENT]
    assert {t.max_runtime_seconds for t in tasks} == {30}


def test_computation_planner_refuses_a_study_without_its_engine(tmp_path: Path) -> None:
    task = golden("g01")
    study = CalculationStudy(study="calculation", expression="x", operations=("simplify",))

    with pytest.raises(ApiError) as error:
        planner(tmp_path).plan(task.id, confirm_task(task, NOW), 60, task, [study], ask_model=False)

    assert refused(error) is ErrorType.UNAVAILABLE


def test_checkers_read_the_targets_they_hold(tmp_path: Path) -> None:
    seen: list[Any] = []

    def build(targets: object) -> SorryRejecting:
        seen.append(targets)
        return SorryRejecting()

    checkers = RunCheckers(build, FileSystemArtifactStore(tmp_path), None, lambda: NOW)
    task = next(t for t in load_golden().tasks if t.id == ODD_SUM)
    target = confirm_task(task, NOW)
    checkers.targets[target.id] = target

    assert seen[0](target.id) == target  # run targets
    assert seen[1](target.id) is None  # lemma obligations know only lemma targets
    assert seen[2](target.id) == target  # the uncached checker of rechecks


def test_golden_suite_service_refuses_an_unknown_task(tmp_path: Path) -> None:
    artifacts = FileSystemArtifactStore(tmp_path)
    checkers = RunCheckers(lambda targets: SorryRejecting(), artifacts, None, lambda: NOW)
    service = GoldenSuiteService(model, "replay", artifacts, lambda: NOW, load_golden(), checkers)
    with pytest.raises(ApiError) as error:
        asyncio.run(service.golden_suite(GoldenSuiteRequest(task_ids=["nope"])))
    assert refused(error) is ErrorType.NOT_FOUND

    result = asyncio.run(service.golden_suite(GoldenSuiteRequest(task_ids=[ODD_SUM])))

    assert len(result.samples) == 1


def test_starter_executor_and_fork_service_run_without_http(tmp_path: Path) -> None:
    async def scenario() -> list[str]:
        store, _, runs, _, _ = system(tmp_path, history=None)
        started = await runs.starter.start(StartRunRequest(golden_task_id=ODD_SUM))
        await asyncio.wait_for(runs.executor.wait(started.run_id), 5)
        assert started.run_id in runs.executor.runs and not runs.executor.tasks
        with pytest.raises(ApiError) as error:
            await runs.forks.fork(started.run_id, ForkRunRequest())
        assert refused(error) is ErrorType.UNAVAILABLE  # no history configured
        types = [e.type for e in store.read(started.run_id)]
        await runs.executor.close()
        return types

    types = asyncio.run(scenario())
    assert types[0] == "run.created" and types[-1] == "run.completed"


def test_fork_service_starts_a_new_run_naming_its_source(tmp_path: Path) -> None:
    async def scenario() -> tuple[UUID, object]:
        store = StoreWithRunIds()
        _, _, runs, _, _ = system(tmp_path, store=store, history=store.read)
        source = await runs.starter.start(StartRunRequest(golden_task_id=ODD_SUM))
        await asyncio.wait_for(runs.executor.wait(source.run_id), 5)
        forked = await runs.forks.fork(source.run_id, ForkRunRequest())
        await asyncio.wait_for(runs.executor.wait(forked.run_id), 5)
        created = next(e for e in store.read(forked.run_id) if e.type == "run.created")
        return source.run_id, created.payload["forked_from"]

    source_id, forked_from = asyncio.run(scenario())
    assert forked_from == {"run_id": str(source_id), "sequence": None}


def test_proposal_service_records_the_checkers_verdict(tmp_path: Path) -> None:
    async def scenario() -> tuple[VerificationStatus, list[str]]:
        store, _, runs, _, _ = system(tmp_path, model=lambda task: None)
        started = await runs.starter.start(
            StartRunRequest(golden_task_id=ODD_SUM, proposals_only=True)
        )
        result = await runs.proposals.propose(started.run_id, ProposalRequest(proof="by simp"))
        await asyncio.wait_for(runs.executor.wait(started.run_id), 5)
        return result.status, [e.type for e in store.read(started.run_id)]

    status, types = asyncio.run(scenario())
    assert status is VerificationStatus.VERIFIED
    assert types.index("proof.step.proposed") < types.index("proof.step.verified")
