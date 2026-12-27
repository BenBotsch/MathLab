"""Runs on imported problems whose statement a person confirmed (F-14.27).

The checker is the fake from the golden-suite tests: it accepts every proof except ``sorry``.
"""

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab.access import HumanRole, Principal
from mathlab.api import API_PREFIX, create_app
from mathlab.benchmarks.external_benchmarks import load_external
from mathlab.core.canonical import CanonicalForm, CanonicalFormProjection
from mathlab.core.contracts import EngineUnavailableError
from mathlab.core.fidelity import FidelityItem
from mathlab.core.status import VerificationStatus
from mathlab.model_adapter import FakeModelAdapter
from mathlab.problems.problem_import import PROBLEM_STREAM_ID
from mathlab.storage.artifacts import enforce_inline_limit
from mathlab.storage.projections import ProofGraphProjection
from test_api_runs import LEAN_IMAGE, ODD_SUM, StoreWithRunIds, system
from test_cli import call, serve
from test_mcp_server import Session

LEAN_CODE = "theorem own (n : Nat) : n + 0 = n"
LEAN = {
    "format": "LEAN",
    "content": LEAN_CODE,
    "title": "Own problem",
    "informal_statement": "Adding zero changes nothing.",
}
CHECKLIST = {item.value: True for item in FidelityItem}
APPROVAL: dict[str, Any] = {"checklist": CHECKLIST}
REJECTION: dict[str, Any] = {"checklist": {**CHECKLIST, "GOAL": False}, "notes": "wrong goal"}


def no_model(task: object) -> Any:
    raise EngineUnavailableError("no model configured")


class Api:
    """API client of one launcher on ``store``; without ``model`` none is configured."""

    def __init__(self, tmp_path: Path, store: StoreWithRunIds, **options: Any) -> None:
        principal = options.pop("principal", None)
        model = options.pop("model", no_model)
        _, bus, self.runs, commands, backend = system(
            tmp_path, model=model, store=store, history=store.read, **options
        )
        self.app = create_app(backend, bus, commands, self.runs)
        if principal is not None:
            self.app.state.principal = principal
        self.client = TestClient(self.app, raise_server_exceptions=False)

    def __enter__(self) -> "Api":
        self.client.__enter__()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.client.__exit__(*exc)

    def post(self, path: str, body: dict[str, Any], status: int) -> Any:
        r = self.client.post(API_PREFIX + path, json=body)
        assert r.status_code == status, r.text
        return r.json()

    def imported(self, **changes: str) -> str:
        problem_id: str = self.post("/problems", {**LEAN, **changes}, 201)["problem_id"]
        return problem_id

    def review(self, problem_id: str, body: dict[str, Any], status: int = 201) -> Any:
        return self.post(f"/problems/{problem_id}/fidelity-reviews", body, status)

    def start(self, problem_id: str, status: int = 202, **extra: Any) -> Any:
        body = {"problem_id": problem_id, "proposals_only": True, **extra}
        return self.post("/runs", body, status)

    def propose(self, run_id: str, proof: str) -> str:
        status: str = self.post(f"/runs/{run_id}/proposals", {"proof": proof}, 200)["status"]
        return status

    def detail(self, run_id: str) -> Any:
        return self.client.get(f"{API_PREFIX}/runs/{run_id}").json()

    def wait(self, run_id: str) -> Any:
        assert self.client.portal is not None
        self.client.portal.call(self.runs.wait, UUID(run_id))
        return self.detail(run_id)


@pytest.fixture
def store() -> StoreWithRunIds:
    return StoreWithRunIds()


@pytest.fixture
def api(tmp_path: Path, store: StoreWithRunIds) -> Iterator[Api]:
    with Api(tmp_path, store) as value:
        yield value


def test_review_is_stored_with_the_archived_statement(api: Api, store: StoreWithRunIds) -> None:
    problem_id = api.imported()
    reviewed = api.review(problem_id, APPROVAL)
    assert reviewed["approved"] is True and reviewed["lean_code"] == LEAN_CODE
    api.review(problem_id, APPROVAL)
    events = [e for e in store.events if e.run_id == PROBLEM_STREAM_ID]
    assert [e.type for e in events] == [
        "problem.created",
        "problem.formalized",
        "statement.fidelity.reviewed",
        "problem.canonicalized",
        "statement.fidelity.reviewed",
    ]
    assert {str(e.problem_id) for e in events} == {problem_id}
    review = events[2].payload
    assert review["statement_hash"] == reviewed["statement_hash"]
    assert review["reviewer"] and review["checklist"] == CHECKLIST


def recorded_form(store: StoreWithRunIds, problem_id: str) -> CanonicalForm:
    forms = CanonicalFormProjection()
    for event in store.events:
        forms.apply(event)
    form = forms.current(UUID(problem_id))
    assert form is not None
    return form


def test_approval_records_the_canonical_form_with_its_domain(
    api: Api, store: StoreWithRunIds
) -> None:
    problem_id = api.imported()
    api.review(problem_id, {**APPROVAL, "scope": [" n is odd "], "exceptions": ["n = 3"]})
    form = recorded_form(store, problem_id)
    assert form.version == 1
    assert form.content.scope == ("n is odd",)
    assert form.content.exceptions == ("n = 3",)
    assert form.content.goal == "n + 0 = n"
    assert [(v.name, v.type) for v in form.content.variables] == [("n", "Nat")]
    events = [e for e in store.events if e.type == "problem.canonicalized"]
    assert [(e.run_id, str(e.problem_id)) for e in events] == [(PROBLEM_STREAM_ID, problem_id)]


def test_comments_of_the_statement_do_not_reach_the_recorded_form(
    api: Api, store: StoreWithRunIds
) -> None:
    lean_code = "-- the right unit\ntheorem own(n : Nat /- any -/) : n + 0 = n -- done"
    problem_id = api.imported(content=lean_code)
    api.review(problem_id, APPROVAL)
    content = recorded_form(store, problem_id).content
    assert (content.goal, content.context) == ("n + 0 = n", ())
    assert [(v.name, v.type) for v in content.variables] == [("n", "Nat")]


def test_later_approval_keeps_or_replaces_the_domain(api: Api, store: StoreWithRunIds) -> None:
    problem_id = api.imported()
    api.review(problem_id, {**APPROVAL, "scope": ["n is odd"], "exceptions": ["n = 3"]})
    api.review(problem_id, APPROVAL)
    assert recorded_form(store, problem_id).version == 1
    api.review(problem_id, {**APPROVAL, "exceptions": []})
    form = recorded_form(store, problem_id)
    assert (form.version, form.content.scope, form.content.exceptions) == (2, ("n is odd",), ())


@pytest.mark.parametrize(
    "lean_code",
    [
        "def twice (n : Nat) := n + n\n\ntheorem own (n : Nat) : twice n = n + n",
        "theorem own [Inhabited Nat] : (0 : Nat) = 0",
    ],
    ids=["context", "outside the subset"],
)
def test_statement_the_parser_cannot_read_keeps_its_signature_as_goal(
    api: Api, store: StoreWithRunIds, lean_code: str
) -> None:
    problem_id = api.imported(content=lean_code)
    api.review(problem_id, {**APPROVAL, "scope": ["n is odd"]})
    form = recorded_form(store, problem_id)
    assert form.content.goal.startswith("theorem own")
    assert form.content.scope == ("n is odd",)


@pytest.mark.parametrize(
    "lean_code",
    [
        LEAN_CODE,
        "def big := 0 -- " + "x" * 20_000 + "\n\ntheorem own (n : Nat) : n + 0 = n",
        "theorem own (n : Nat) : " + "n + " * 4_000 + "0 = 0",
    ],
    ids=["small statement", "large context", "large goal"],
)
def test_recorded_form_fits_into_an_event(api: Api, store: StoreWithRunIds, lean_code: str) -> None:
    problem_id = api.imported(content=lean_code)
    api.review(problem_id, {**APPROVAL, "scope": ["s" * 2_000] * 3, "exceptions": ["e" * 1_900]})
    for event in store.events:
        if event.type == "problem.canonicalized":
            enforce_inline_limit(event.payload)
    goal = recorded_form(store, problem_id).content.goal
    assert goal.startswith("sha256:") == (len(lean_code) > 1_000)


def test_domain_above_the_limit_records_nothing(api: Api, store: StoreWithRunIds) -> None:
    problem_id = api.imported()
    api.review(problem_id, {**APPROVAL, "scope": ["s" * 2_000] * 3})
    before = store.types()
    api.review(problem_id, {**APPROVAL, "exceptions": ["e" * 2_000]}, 422)  # with the kept scope
    assert store.types() == before


@pytest.mark.parametrize(
    "body",
    [
        {**REJECTION, "scope": ["n is odd"]},
        {**REJECTION, "exceptions": []},
        {**APPROVAL, "scope": ["  "]},
        {**APPROVAL, "exceptions": ["x"] * 51},
        {**APPROVAL, "scope": ["\u00fc" * 2_000] * 3},
    ],
)
def test_review_with_an_invalid_domain_records_nothing(
    api: Api, store: StoreWithRunIds, body: dict[str, Any]
) -> None:
    problem_id = api.imported()
    assert api.review(problem_id, body, 422)["error"] == "VALIDATION_ERROR"
    assert store.types() == ["problem.created"]


def test_run_needs_a_valid_confirmation(api: Api, store: StoreWithRunIds) -> None:
    problem_id = api.imported()
    assert api.start(problem_id, 409)["error"] == "CONFLICT"
    assert api.review(problem_id, REJECTION)["approved"] is False
    api.start(problem_id, 409)
    api.review(problem_id, APPROVAL)
    api.review(problem_id, REJECTION)  # the latest review decides
    api.start(problem_id, 409)
    api.start(api.imported(), 409)  # a review counts for its own problem only
    assert "run.created" not in store.types()


@pytest.mark.parametrize(
    "body",
    [
        {"checklist": {"GOAL": True}},
        {"checklist": {**CHECKLIST, "GOAL": False}},  # rejection without notes
        {"checklist": {**CHECKLIST, "GOAL": "yes"}},
        {**APPROVAL, "lean_code": "theorem other : True"},
        {**APPROVAL, "reviewer": "someone else"},
    ],
)
def test_invalid_reviews_are_refused(
    api: Api, store: StoreWithRunIds, body: dict[str, Any]
) -> None:
    api.review(api.imported(), body, 422)
    assert store.types() == ["problem.created"]


@pytest.mark.parametrize(
    "changes",
    [
        {"format": "TEXT"},
        {"content": LEAN_CODE + " := by simp"},
        {"content": LEAN_CODE + " sorry"},
        {"content": "def x : Nat"},
        {"content": "def x : Nat := sorry\n\n" + LEAN_CODE},
        {"content": "axiom x : False\n\n" + LEAN_CODE},
        {"content": "open Nat\n\n" + LEAN_CODE + " := by simp"},
    ],
)
def test_only_bare_lean_theorems_can_be_confirmed(api: Api, changes: dict[str, str]) -> None:
    body = {**LEAN, **changes}
    if body["format"] == "TEXT":
        del body["informal_statement"]
    problem_id = api.post("/problems", body, 201)["problem_id"]
    api.review(problem_id, APPROVAL, 422)
    api.start(problem_id, 422)


def test_unknown_problem_and_ambiguous_start(api: Api) -> None:
    unknown = str(uuid4())
    api.review(unknown, APPROVAL, 404)
    api.start(unknown, 404)
    api.post("/runs", {}, 422)
    api.start(unknown, 422, golden_task_id=ODD_SUM)


def test_observer_cannot_confirm(tmp_path: Path, store: StoreWithRunIds, api: Api) -> None:
    problem_id = api.imported()
    observer = Principal(name="guest", role=HumanRole.OBSERVER)
    with Api(tmp_path, store, principal=observer) as guest:
        guest.review(problem_id, APPROVAL, 403)
    assert store.types() == ["problem.created"]


def test_run_without_a_model_waits_for_a_verified_proposal(
    api: Api, store: StoreWithRunIds
) -> None:
    problem_id = api.imported()
    reviewed = api.review(problem_id, APPROVAL)
    api.start(problem_id, 503, proposals_only=False)  # a search still needs a model
    started = api.start(problem_id)
    run_id = started["run_id"]
    assert started["problem_id"] == problem_id and started["golden_task_id"] == ""
    assert api.propose(run_id, "by sorry") == "REJECTED"
    time.sleep(0.7)  # longer than one poll of the waiting agent
    detail = api.detail(run_id)
    assert detail["status"] == "RUNNING"
    assert "proof.completed" not in store.types()
    created = detail["created"]
    assert created["statement_hash"] == reviewed["statement_hash"]
    assert created["lean_code"] == LEAN_CODE and created["title"] == LEAN["title"]
    assert created["natural_statement"] == LEAN["informal_statement"]
    assert created["max_model_calls"] == 0 and created["mode"] == "BLIND_REDISCOVERY"
    assert api.propose(run_id, "by simp") == "VERIFIED"
    assert api.wait(run_id)["status"] == "COMPLETED"
    # The accepted proposal completes the proof (F-04.19).
    log = store.read(UUID(run_id))
    [verified] = [e for e in log if e.type == "proof.step.verified"]
    [completed] = [e for e in log if e.type == "proof.completed"]
    result_id = verified.payload["verification_result_id"]
    assert completed.payload["verification_result_id"] == result_id
    assert completed.agent_id == verified.agent_id
    graph = ProofGraphProjection()
    for event in log:
        graph.apply(event)
    attempt = graph.state()[UUID(run_id)].attempts[UUID(str(completed.payload["attempt_id"]))]
    assert attempt.verification is VerificationStatus.VERIFIED
    [row] = api.client.get(f"{API_PREFIX}/overview").json()["problems"]
    assert (row["problem_id"], row["status"]) == (problem_id, "PROVED")


def test_golden_task_also_runs_without_a_model(api: Api) -> None:
    run_id = api.post("/runs", {"golden_task_id": ODD_SUM, "proposals_only": True}, 202)["run_id"]
    assert api.propose(run_id, "by simp") == "VERIFIED"
    assert api.wait(run_id)["status"] == "COMPLETED"


def test_waiting_run_pauses_resumes_and_stops(api: Api) -> None:
    problem_id = api.imported()
    api.review(problem_id, APPROVAL)
    run_id = api.start(problem_id)["run_id"]
    version = 0
    answers = []
    for type_ in ("run.pause", "run.resume", "run.stop"):
        body = {
            "command_id": type_,
            "type": type_,
            "run_id": run_id,
            "requested_by": "user",
            "expected_state_version": version,
            "parameters": {"confirm": True} if type_ == "run.stop" else {},
        }
        r = api.client.post(f"{API_PREFIX}/runs/{run_id}/commands", json=body)
        assert r.is_success, r.text
        version = r.json()["state_version"]
        answers.append(r.json()["run_status"])
    assert answers[:2] == ["PAUSED", "RUNNING"]
    assert api.wait(run_id)["status"] == "CANCELLED"  # the stop command does not wait for the end


def test_waiting_run_ends_at_its_time_limit(api: Api, store: StoreWithRunIds) -> None:
    problem_id = api.imported()
    api.review(problem_id, APPROVAL)
    api.wait(api.start(problem_id, runtime_seconds=1)["run_id"])
    assert store.events[-1].type == "run.completed"
    assert store.events[-1].payload["stop_reason"] == "RUNTIME_BUDGET"


def test_confirmation_and_fork_survive_a_restart(tmp_path: Path, store: StoreWithRunIds) -> None:
    with Api(tmp_path, store) as first:
        problem_id = first.imported()
        first.review(problem_id, APPROVAL)
        source = first.start(problem_id)
        first.propose(source["run_id"], "by simp")
        first.wait(source["run_id"])
    with Api(tmp_path, store) as second:
        fork = second.post(f"/runs/{source['run_id']}/fork", {}, 202)
        assert fork["statement_id"] == source["statement_id"]
        assert fork["problem_id"] == problem_id
        created = second.detail(fork["run_id"])["created"]
        assert created["max_model_calls"] == 0
        assert created["forked_from"]["run_id"] == source["run_id"]
        second.propose(fork["run_id"], "by simp")
        assert second.wait(fork["run_id"])["status"] == "COMPLETED"


def test_runs_on_one_problem_share_the_target(tmp_path: Path, store: StoreWithRunIds) -> None:
    """Forgetting an ended run must not take the target from one still executing."""
    with Api(tmp_path, store, ended_runs=0) as api:
        problem_id = api.imported()
        api.review(problem_id, APPROVAL)
        first, second = (api.start(problem_id)["run_id"] for _ in range(2))
        api.propose(first, "by simp")
        api.wait(first)
        assert len(api.runs._targets) == 1
        assert api.propose(second, "by simp") == "VERIFIED"
        api.wait(second)
        assert api.runs._targets == {}


def test_model_searches_on_a_confirmed_problem(tmp_path: Path, store: StoreWithRunIds) -> None:
    with Api(tmp_path, store, model=lambda task: FakeModelAdapter(["by simp"])) as api:
        problem_id = api.imported()
        api.review(problem_id, APPROVAL)
        run_id = api.start(problem_id, proposals_only=False)["run_id"]
        assert api.wait(run_id)["status"] == "COMPLETED"
    assert "proof.step.verified" in store.types()


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_lean_judges_proposals_on_an_own_problem(tmp_path: Path, store: StoreWithRunIds) -> None:
    with Api(tmp_path, store, lean_image=LEAN_IMAGE) as api:
        problem_id = api.imported()
        api.review(problem_id, APPROVAL)
        run_id = api.start(problem_id)["run_id"]
        assert api.propose(run_id, "by exact absurd rfl") == "REJECTED"
        assert api.propose(run_id, "by simp") == "VERIFIED"
        assert api.wait(run_id)["status"] == "COMPLETED"


def test_lemmas_of_the_search_are_stated_in_the_context_of_the_target(
    tmp_path: Path, store: StoreWithRunIds
) -> None:
    """F-04.20: a lemma may use the definitions the model was shown with the target."""
    context = "def Small (n : Nat) : Prop := n < 2"
    reply = "theorem one_small : Small 1 := by decide\nby simp"
    with Api(tmp_path, store, model=lambda task: FakeModelAdapter([reply])) as api:
        problem_id = api.imported(content=f"{context}\n\ntheorem own : Small 0")
        api.review(problem_id, APPROVAL)
        api.wait(api.start(problem_id, proposals_only=False)["run_id"])
    goals = [e.payload["goal"] for e in store.events if e.type == "proof.goal.created"]
    assert f"{context}\n\ntheorem one_small : Small 1" in goals


def test_context_is_part_of_the_confirmed_statement(api: Api) -> None:
    """F-04.20: another context is another problem statement with a hash of its own."""
    hashes = set()
    for bound in (2, 3):
        code = f"open Nat\n\ndef Small (n : Nat) : Prop := n < {bound}\n\ntheorem own : Small 0"
        reviewed = api.review(api.imported(content=code), APPROVAL)
        assert reviewed["lean_code"] == code
        hashes.add(reviewed["statement_hash"])
    assert len(hashes) == 2


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
@pytest.mark.parametrize(
    ("benchmark", "task_id", "wrong", "proof"),
    [
        # ``9!`` needs ``open scoped Nat``.
        ("minif2f", "mathd_numbertheory_739", "by omega", "by decide"),
        # The context defines ``Subgroup.relindex``.
        (
            "proofnet",
            "Dummit_Foote_exercise_3_2_11",
            "by simp",
            "by\n  unfold Subgroup.relindex\n  rw [mul_comm]\n"
            "  exact (Subgroup.relIndex_mul_index hHK).symm",
        ),
    ],
)
def test_lean_checks_benchmark_tasks_with_context_in_a_run(
    tmp_path: Path,
    store: StoreWithRunIds,
    benchmark: str,
    task_id: str,
    wrong: str,
    proof: str,
) -> None:
    """F-04.20: the hash of the run target is the one the benchmark records."""
    task = next(t for t in load_external(benchmark).tasks if t.id == task_id)
    with Api(tmp_path, store, lean_image=LEAN_IMAGE) as api:
        problem_id = api.imported(content=task.source)
        assert api.review(problem_id, APPROVAL)["statement_hash"] == task.statement_hash
        run_id = api.start(problem_id)["run_id"]
        assert api.propose(run_id, wrong) == "REJECTED"
        assert api.propose(run_id, proof) == "VERIFIED"
        assert api.wait(run_id)["status"] == "COMPLETED"


@pytest.fixture
def served(tmp_path: Path, store: StoreWithRunIds) -> Iterator[tuple[str, Api]]:
    api = Api(tmp_path, store)
    for url in serve(api.app):
        yield url, api


def test_claude_code_proves_a_confirmed_problem_over_mcp(served: tuple[str, Api]) -> None:
    url, api = served
    mcp = Session(url)
    problem_id = mcp.tool("import_problem", **LEAN)["problem_id"]
    arguments = {"problem_id": problem_id, "proposals_only": True}
    call_ = {"name": "start_run", "arguments": arguments}
    refused = mcp.send("tools/call", call_)["result"]
    assert refused["isError"] is True and "confirm" in refused["content"][0]["text"]
    api.review(problem_id, APPROVAL)  # a person, over the API
    run_id = mcp.tool("start_run", **arguments)["run_id"]
    assert mcp.tool("propose_proof", run_id=run_id, proof="by simp")["status"] == "VERIFIED"
    assert mcp.finished(run_id)[-1]["payload"]["final_status"] == "COMPLETED"


@pytest.mark.parametrize("bad", [{"proposals_only": 1}, {"problem_id": "../runs"}])
def test_mcp_checks_the_new_arguments(served: tuple[str, Api], bad: dict[str, Any]) -> None:
    answer = Session(served[0]).send("tools/call", {"name": "start_run", "arguments": bad})
    assert "error" in answer


def test_cli_starts_a_run_on_a_confirmed_problem(served: tuple[str, Api]) -> None:
    url, api = served
    problem_id = api.imported()
    args = ("runs", "start", "--problem", problem_id, "--proposals-only")
    assert call(url, *args)[0] != 0
    api.review(problem_id, APPROVAL)
    code, out = call(url, *args)
    assert code == 0 and f"on problem {problem_id}" in out
    code, out = call(url, "--json", *args)
    run_id = json.loads(out)["run_id"]
    code, out = call(url, "runs", "propose", run_id, "by simp")
    assert code == 0 and "VERIFIED" in out
    with pytest.raises(SystemExit):
        call(url, "runs", "start", ODD_SUM, "--problem", problem_id)
