"""Workflow A takes the text of a problem in as a run that waits for a person (F-22.10)."""

# ruff: noqa: RUF001  (Lean notation in statements)

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mathlab.api import API_PREFIX, create_app
from mathlab.core.contracts import (
    EngineFailureError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
)
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import RunCreated
from mathlab.core.run import RunStatus
from mathlab.core.workflow import Workflow
from mathlab.model_adapter import FakeModelAdapter
from mathlab.overview import RunInput, build_overview
from mathlab.permissions import tool_rights
from mathlab.post_run import post_process_on_end
from mathlab.storage.workflows import InMemoryWorkflowStore
from mathlab.workflow_binding import Binding, UnboundStepError, require_bound
from mathlab.workflow_intake import MAX_PROBLEM_CHARS, parse_extraction
from mathlab.workflows import standard_workflows
from test_api_runs import ODD_SUM, VERSIONS, MemoryKnowledge, StoreWithRunIds, system
from test_cli import call, serve
from test_tactic_generator import NOW

TEXT = "Show that n - 1 < n for every number n."
AMBIGUITY = {
    "excerpt": "every number n",
    "readings": [
        {"label": "NAT", "interpretation": "n is a natural number"},
        {"label": "INT", "interpretation": "n is an integer"},
    ],
    "relevant": True,
    "rationale": "The claim fails for 0 in the natural numbers.",
}
IN_INT = "theorem t (n : ℤ) : n - 1 < n"
IN_NAT = "theorem t (n : ℕ) : n - 1 < n"
WAITING = "human.escalation.requested"


def extraction(type_: str | None = "ℤ", *ambiguities: Any, goal: str | None = "n - 1 < n") -> str:
    variable = {"name": "n", "type": type_, "quantifier": "UNIVERSAL"}
    return json.dumps({"variables": [variable], "goal": goal, "ambiguities": list(ambiguities)})


class Checker:
    """Accepts every statement but those in ``rejected``."""

    def __init__(self, *rejected: str, error: Exception | None = None) -> None:
        self.rejected = rejected
        self.error = error
        self.seen: list[str] = []

    async def open_goal(self, statement: str, ctx: RequestContext) -> object:
        self.seen.append(statement)
        if self.error is not None:
            raise self.error
        if statement.endswith(self.rejected):
            raise EngineFailureError("unknown identifier", FailureCode.SYNTAX_ERROR)
        return object()


class Setup:
    """A server in memory with a scripted model, an imported problem and a fake Lean."""

    def __init__(
        self, path: Path, *replies: str, checker: Any = None, fail: Any = None, **options: Any
    ) -> None:
        self.prompts: list[str] = []
        script = iter(replies)

        def reply(prompt: str) -> str:
            self.prompts.append(prompt)
            return next(script)

        self.checker = Checker() if checker is None else checker
        self.store = StoreWithRunIds()
        options = {
            "statement_checker": self.checker,
            "history": self.store.read,
            "store": self.store,
        } | options
        model = FakeModelAdapter(reply, fail_with=fail)
        _, bus, self.runs, commands, backend = system(path, model=lambda task: model, **options)
        self.app = create_app(backend, bus, commands, self.runs)

    @contextmanager
    def client(self) -> Iterator[TestClient]:
        with TestClient(self.app) as client:
            yield client

    def add(self, client: TestClient, content: str = TEXT, format_: str = "TEXT") -> str:
        body = {"format": format_, "content": content, "title": "Predecessor"}
        if format_ == "LEAN":
            body["informal_statement"] = TEXT
        answer = client.post(f"{API_PREFIX}/problems", json=body)
        assert answer.status_code == 201, answer.text
        return str(answer.json()["problem_id"])

    def start(self, client: TestClient, problem: str | None = None, **body: Any) -> Any:
        problem = problem or self.add(client)
        return client.post(f"{API_PREFIX}/intake-runs", json={"problem_id": problem} | body)

    def begin(self, client: TestClient, **body: Any) -> UUID:
        started = self.start(client, **body)
        assert started.status_code == 202, started.text
        return UUID(started.json()["run_id"])

    def question(self, run_id: UUID, number: int = 1) -> dict[str, Any]:
        """The ``number``-th question of the run, once it was asked."""

        def asked() -> bool:
            return len(of_type(self.store.read(run_id), WAITING)) >= number

        until(asked)
        payload: dict[str, Any] = dict(
            of_type(self.store.read(run_id), WAITING)[number - 1].payload
        )
        return payload

    def command(self, client: TestClient, run_id: UUID, type_: str, **parameters: Any) -> None:
        run = f"{API_PREFIX}/runs/{run_id}"
        body = {
            "command_id": str(uuid4()),
            "type": type_,
            "run_id": str(run_id),
            "requested_by": "tester",
            "expected_state_version": client.get(run).json()["state_version"],
            "parameters": parameters,
        }
        if "agent_id" in parameters:
            body["agent_id"] = parameters.pop("agent_id")
        answer = client.post(f"{run}/commands", json=body)
        assert answer.status_code < 300, answer.text

    def answer(self, client: TestClient, run_id: UUID, text: str, number: int = 1) -> None:
        asked = self.question(run_id, number)["escalation_id"]
        self.command(client, run_id, "escalation.resolve", escalation_id=asked, resolution=text)

    def end(self, client: TestClient, run_id: UUID) -> list[EventEnvelope]:
        assert client.portal is not None
        client.portal.call(self.runs.wait, run_id)
        return self.store.read(run_id)


def until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def of_type(events: list[EventEnvelope], type_: str) -> list[EventEnvelope]:
    return [e for e in events if e.type == type_]


def steps(events: list[EventEnvelope]) -> list[tuple[str, str]]:
    return [
        (str(e.payload["step"]), str(e.payload["result"]))
        for e in of_type(events, "workflow.step.finished")
    ]


def outcome(events: list[EventEnvelope]) -> str:
    [finished] = of_type(events, "workflow.run.finished")
    return str(finished.payload["outcome"])


def test_an_ambiguity_stops_the_run_until_a_person_answers(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(None, AMBIGUITY), extraction("ℤ"), IN_INT)
    with setup.client() as client:
        run_id = setup.begin(client)
        question = setup.question(run_id)
        time.sleep(0.2)
        waiting = setup.store.read(run_id)
        status = client.get(f"{API_PREFIX}/runs/{run_id}").json()["status"]
        calls = len(setup.prompts)
        setup.answer(client, run_id, " INT ")
        events = setup.end(client, run_id)

    # Nothing goes on without the answer.
    assert (status, calls) == ("RUNNING", 1)
    assert steps(waiting) == [("extract", "PARTIAL")]
    assert question["reason_code"] == "AMBIGUOUS_FORMALIZATION"
    assert "NAT: n is a natural number" in question["reason"]
    # The answer selects the reading, which the text is read under again.
    assert steps(events) == [
        ("extract", "PARTIAL"),
        ("clarify", "SUCCEEDED"),
        ("formalize", "SUCCEEDED"),
        ("fidelity", "SUCCEEDED"),
        ("classify", "SUCCEEDED"),
    ]
    assert outcome(events) == "COMPLETED"
    assert "Confirmed reading of passage 1: n is an integer" in setup.prompts[1]
    [resolved] = of_type(events, "problem.ambiguity.resolved")
    [recorded] = of_type(events, "problem.ambiguity.recorded")
    assert resolved.payload["ambiguity_id"] == recorded.payload["ambiguity_id"]
    assert [e.payload["version"] for e in of_type(events, "problem.canonicalized")] == [1, 2]
    [checked] = of_type(events, "problem.candidate.checked")
    assert (checked.payload["lean_code"], checked.payload["status"]) == (IN_INT, "MATCH")
    assert len(of_type(events, "problem.classified")) == 1
    # The candidate stays a proposal: nothing is confirmed, formalized or verified.
    types = {e.type for e in events}
    assert not types & {"problem.formalized", "statement.fidelity.reviewed", "proof.step.verified"}
    created = events[0].payload
    assert [created[k] for k in ("statement_id", "statement_hash", "lean_code")] == [None] * 3
    assert created["natural_statement"] == TEXT


def test_an_answer_that_is_no_reading_is_asked_again(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(None, AMBIGUITY), extraction("ℕ"), IN_NAT)
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.answer(client, run_id, "both?")
        setup.answer(client, run_id, "NAT", 2)
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED"
    assert len(of_type(events, WAITING)) == 2
    assert len(of_type(events, "problem.ambiguity.resolved")) == 1


def test_a_clear_text_needs_no_person(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(), IN_INT)
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    assert outcome(events) == "COMPLETED" and not of_type(events, WAITING)
    assert [s for s, _ in steps(events)] == ["extract", "formalize", "fidelity", "classify"]


def test_an_irrelevant_ambiguity_is_recorded_but_not_asked(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction("ℤ", AMBIGUITY | {"relevant": False}), IN_INT)
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    assert outcome(events) == "COMPLETED" and not of_type(events, WAITING)
    assert len(of_type(events, "problem.ambiguity.recorded")) == 1


def test_an_ambiguity_found_after_the_answer_is_asked_too(tmp_path: Path) -> None:
    other = AMBIGUITY | {"excerpt": "Show that"}
    setup = Setup(
        tmp_path,
        extraction(None, AMBIGUITY),
        extraction("ℤ", AMBIGUITY, other),
        extraction("ℤ"),
        IN_INT,
    )
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.answer(client, run_id, "INT")
        assert "Show that" in setup.question(run_id, 2)["reason"]
        setup.answer(client, run_id, "INT", 2)
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED"
    # The settled passage is not asked again although the model named it again.
    assert len(of_type(events, WAITING)) == 2
    assert ("formalize", "PARTIAL") in steps(events)


def test_a_stop_ends_the_waiting_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(None, AMBIGUITY))
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.question(run_id)
        setup.command(client, run_id, "run.stop", confirm=True)
        events = setup.end(client, run_id)
    [ended] = of_type(events, "run.completed")
    assert ended.payload["final_status"] == "CANCELLED"


def test_a_pause_keeps_the_question_and_the_answer_waits_for_the_resume(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(None, AMBIGUITY), extraction("ℤ"), IN_INT)
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.question(run_id)
        setup.command(client, run_id, "run.pause")
        setup.answer(client, run_id, "INT")
        time.sleep(0.2)
        assert len(setup.prompts) == 1
        setup.command(client, run_id, "run.resume")
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED" and len(of_type(events, WAITING)) == 1


def test_waiting_costs_no_runtime_budget(tmp_path: Path) -> None:
    workflows = InMemoryWorkflowStore(tool_rights())
    data = standard_workflows()["problem_intake"].model_dump(mode="json")
    data["budget"]["max_runtime_seconds"] = 1
    workflows.save("short", Workflow.model_validate(data), NOW)
    setup = Setup(
        tmp_path, extraction(None, AMBIGUITY), extraction("ℤ"), IN_INT, workflows=workflows
    )
    with setup.client() as client:
        run_id = setup.begin(client, workflow="short")
        setup.question(run_id)
        time.sleep(1.3)
        setup.answer(client, run_id, "INT")
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED"


def test_a_candidate_that_differs_goes_back_with_the_findings(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(), IN_NAT, IN_INT)
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    assert outcome(events) == "COMPLETED"
    checked = [e.payload["status"] for e in of_type(events, "problem.candidate.checked")]
    assert checked == ["SEMANTIC_MISMATCH", "MATCH"]
    assert "An earlier statement was not accepted:" in setup.prompts[2]
    assert IN_NAT in setup.prompts[2]


def test_a_problem_whose_candidates_all_differ_is_not_admitted(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(), IN_NAT, IN_NAT, IN_NAT)
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    [finished] = of_type(events, "workflow.run.finished")
    assert (finished.payload["reason"], finished.payload["outcome"]) == ("VISIT_LIMIT", None)
    assert not of_type(events, "problem.classified")


# The same claim in other words: the comparison finds no difference, but cannot call it the same.
UNDECIDED = "theorem t (n : ℤ) : Int.pred n < n"


@pytest.mark.parametrize("reply", ["JA", " ja "])
def test_a_person_decides_what_the_comparison_cannot(tmp_path: Path, reply: str) -> None:
    setup = Setup(tmp_path, extraction(), UNDECIDED)
    with setup.client() as client:
        run_id = setup.begin(client)
        question = setup.question(run_id)
        assert UNDECIDED in question["reason"] and question["reason_code"] == "OTHER"
        setup.answer(client, run_id, "JA, aber nur für n > 0")
        setup.answer(client, run_id, reply, 2)
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED" and len(setup.prompts) == 2


@pytest.mark.parametrize(("reply", "result"), [("JA", "COMPLETED"), ("NEIN", "FAILURE")])
def test_a_person_also_decides_on_the_last_candidate(
    tmp_path: Path, reply: str, result: str
) -> None:
    setup = Setup(tmp_path, extraction(), IN_NAT, IN_NAT, UNDECIDED)
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.answer(client, run_id, reply)
        events = setup.end(client, run_id)
    assert outcome(events) == result
    assert len(of_type(events, "problem.classified")) == (result == "COMPLETED")


def test_a_follow_up_to_an_agent_of_the_intake_changes_nothing(tmp_path: Path) -> None:
    second = AMBIGUITY | {"excerpt": "predecessor"}
    setup = Setup(tmp_path, extraction(None, AMBIGUITY, second), extraction("ℤ"), IN_INT)
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.answer(client, run_id, "INT")
        setup.question(run_id, 2)
        for agent in ("clarify", "extract"):
            started = of_type(setup.store.read(run_id), "agent.started")
            execution = next(e.payload["execution_id"] for e in started if e.agent_id == agent)
            setup.command(
                client,
                run_id,
                "agent.follow_up",
                agent_id=agent,
                execution_id=execution,
                instruction="again",
            )
        until(
            lambda: (
                sum(
                    "no follow-up" in str(e.payload)
                    for e in of_type(setup.store.read(run_id), "agent.result.reported")
                )
                == 2
            )
        )
        setup.answer(client, run_id, "INT", 2)
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED"
    assert len(of_type(events, WAITING)) == 2 and len(setup.prompts) == 3


def test_an_unusable_reply_after_an_answer_is_repeated_once(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(None, AMBIGUITY), "no JSON", extraction("ℤ"), IN_INT)
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.answer(client, run_id, "int")
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED" and len(setup.prompts) == 4


def test_a_refusal_with_its_reason_reaches_the_next_candidate(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(), UNDECIDED, IN_INT)
    with setup.client() as client:
        run_id = setup.begin(client)
        setup.answer(client, run_id, "NEIN: n soll ein Parameter sein")
        events = setup.end(client, run_id)
    assert outcome(events) == "COMPLETED"
    assert "n soll ein Parameter sein" in setup.prompts[2]


def test_an_unusable_reply_is_repeated_once(tmp_path: Path) -> None:
    setup = Setup(tmp_path, "Sure!", extraction(), IN_INT)
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    assert outcome(events) == "COMPLETED"
    assert "Your previous reply was not usable" in setup.prompts[1]


@pytest.mark.parametrize(
    "replies",
    [("no", "no"), (extraction(goal=None),), (extraction(), IN_NAT, IN_NAT)],
    ids=["unreadable", "no claim", "does not elaborate"],
)
def test_a_text_without_a_usable_reading_is_rejected(
    tmp_path: Path, replies: tuple[str, ...]
) -> None:
    setup = Setup(tmp_path, *replies, checker=Checker(IN_NAT))
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    assert outcome(events) == "FAILURE"
    assert not of_type(events, "problem.candidate.checked")


@pytest.mark.parametrize("part", ["model", "lean"])
def test_an_engine_that_is_down_fails_the_run_and_not_the_problem(
    tmp_path: Path, part: str
) -> None:
    down = EngineUnavailableError("down")
    setup = Setup(
        tmp_path,
        extraction(),
        IN_INT,
        checker=Checker(error=down if part == "lean" else None),
        fail=down if part == "model" else None,
    )
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    assert not of_type(events, "problem.classified")
    assert outcome(events) == "FAILURE"
    notes = [str(e.payload) for e in of_type(events, "agent.result.reported")]
    assert any("EngineUnavailableError: down" in note for note in notes)


def test_refused_starts_create_no_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    with setup.client() as client:
        problem = setup.add(client)
        before = setup.store.run_ids()
        assert setup.start(client, str(uuid4())).status_code == 404
        assert setup.start(client, problem, proof="by simp").status_code == 422
        assert setup.start(client, problem, workflow="unknown").status_code == 404
        assert setup.start(client, problem, workflow="verification").status_code == 409
        long = setup.add(client, "x" * (MAX_PROBLEM_CHARS + 1))
        assert setup.start(client, long).status_code == 409
        lean = setup.add(client, IN_INT, "LEAN")
        assert setup.start(client, lean).status_code == 409
        url = f"{API_PREFIX}/workflow-runs"
        for subject in ({"golden_task_id": ODD_SUM}, {"problem_id": problem}):
            refused = client.post(url, json={"workflow": "problem_intake"} | subject)
            assert refused.status_code == 409
            assert "intake run" in refused.text
        promotion = {"workflow": "problem_intake"}
        assert client.post(f"{API_PREFIX}/workflow-standards", json=promotion).status_code == 409
    assert setup.store.run_ids() == before


def test_a_server_without_lean_says_so(tmp_path: Path) -> None:
    setup = Setup(tmp_path, statement_checker=None)
    with setup.client() as client:
        assert setup.start(client).status_code == 503


def test_an_intake_run_is_no_proof_attempt(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(), IN_INT)
    with setup.client() as client:
        run_id = setup.begin(client)
        events = setup.end(client, run_id)
        assert client.post(f"{API_PREFIX}/runs/{run_id}/fork", json={}).status_code == 409
        detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
    assert detail["created"] is None
    assert detail["intake"]["natural_statement"] == TEXT
    assert detail["limits"]["model_calls"] == detail["intake"]["max_model_calls"]
    overview = build_overview([RunInput(run_id=run_id, status=RunStatus.COMPLETED, events=events)])
    assert overview.success.runs == 0


def test_the_end_hooks_accept_a_run_without_a_statement(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store, knowledge = StoreWithRunIds(), MemoryKnowledge()
    setup = Setup(
        tmp_path,
        extraction(),
        IN_INT,
        store=store,
        history=store.read,
        on_run_end=post_process_on_end(store, knowledge, VERSIONS),
    )
    setup.store = store
    with setup.client() as client:
        events = setup.end(client, setup.begin(client))
    [processed] = of_type(events, "run.postprocessed")
    assert processed.payload["knowledge_failed"] is False
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    assert not of_type(events, "replay.data.marked")


@pytest.mark.parametrize("missing", ["statement_id", "statement_hash", "lean_code"])
def test_a_run_names_its_whole_statement_or_none(missing: str) -> None:
    fields: dict[str, Any] = {
        "problem_id": uuid4(),
        "title": "t",
        "mode": "BLIND_REDISCOVERY",
        "max_model_calls": 1,
        "max_runtime_seconds": 1,
        "statement_id": uuid4(),
        "statement_hash": "hash",
        "lean_code": IN_INT,
    }
    with pytest.raises(ValidationError, match="belong together"):
        RunCreated.model_validate(fields | {missing: None}, strict=False)


def test_the_cli_starts_it_on_a_problem(tmp_path: Path) -> None:
    setup = Setup(tmp_path, extraction(), IN_INT)
    with setup.client() as client:
        problem = setup.add(client)
    for url in serve(setup.app):
        begin = ("workflows", "intake", problem, "--watch")
        code, text = call(url, *begin)
        assert code == 0, text
        assert "problem.candidate.checked" in text


def test_the_standard_workflow_is_bound() -> None:
    assert require_bound(standard_workflows()["problem_intake"]) is Binding.INTAKE


@pytest.mark.parametrize(
    ("step", "values", "message"),
    [
        ("extract", {"role": "CRITIC", "tools": []}, "role"),
        ("formalize", {"tools": ["model.complete"]}, "tools"),
        ("classify", {"parallel": 2}, "in parallel"),
    ],
)
def test_steps_that_ask_for_something_else_are_refused(
    step: str, values: dict[str, Any], message: str
) -> None:
    data = standard_workflows()["problem_intake"].model_dump(mode="json")
    [found] = [s for s in data["steps"] if s["id"] == step]
    found.update(values)
    with pytest.raises(UnboundStepError, match=message):
        require_bound(Workflow.model_validate(data))


def test_an_approval_must_say_where_an_accepted_candidate_goes() -> None:
    data = standard_workflows()["problem_intake"].model_dump(mode="json")
    data["transitions"] = [
        t for t in data["transitions"] if (t["source"], t["when"]) != ("clarify", "PARTIAL")
    ]
    with pytest.raises(UnboundStepError, match="PARTIAL"):
        require_bound(Workflow.model_validate(data))


def test_a_fenced_reply_is_read_and_hidden_characters_are_dropped() -> None:
    hidden = AMBIGUITY | {"rationale": "a\u202eb\nc"}
    [found] = parse_extraction(f"```json\n{extraction('ℤ', hidden)}\n```").ambiguities
    assert "\u202e" not in found.rationale and "\n" not in found.rationale


@pytest.mark.parametrize(
    "change",
    [
        {"readings": AMBIGUITY["readings"][:1]},  # type: ignore[index]
        {"readings": [AMBIGUITY["readings"][0]] * 2},  # type: ignore[index]
        {"excerpt": "\u200b"},
        {"relevant": "yes"},
    ],
)
def test_an_ambiguity_nobody_could_answer_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        parse_extraction(extraction("ℤ", AMBIGUITY | change))
