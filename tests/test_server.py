"""Server entry point (F-14.14).

The restart test needs PostgreSQL and runs when ``MATHLAB_TEST_DATABASE_URL`` is set.
"""

import asyncio
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from mathlab import server, workflow_lemmas
from mathlab.api import API_PREFIX
from mathlab.api.runs import RunLauncher
from mathlab.core.contracts import EngineFailureError, EngineUnavailableError, FailureCode
from mathlab.core.event import EventEnvelope
from mathlab.core.profile import ProfileRef
from mathlab.engines.lean_check import TOOLCHAIN
from mathlab.engines.smt_engine import SmtEngine
from mathlab.engines.sympy_engine import SymPyEngine
from mathlab.engines.verification_cache import VerificationCache, dependencies_from_manifest
from mathlab.model_adapter import FakeModelAdapter
from mathlab.ops.user_quota import UserQuota
from mathlab.problems.golden import GoldenTask
from mathlab.proof_report import CREATED, ProofReport
from mathlab.proofs.lemma_extraction import ExtractedLemmas
from mathlab.proofs.lemmas import LemmaCandidate
from mathlab.server import DEFAULT_HOST, ServerConfig, build_app, main, parse_args
from mathlab.simulation import NumericEngine
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.storage.events import PostgresEventStore
from mathlab.storage.knowledge import PostgresKnowledgeStore
from mathlab.storage.profiles import PostgresProfileStore
from test_api_runs import ODD_SUM, REPLIES
from test_golden_suite import SorryRejecting
from test_problem_runs import APPROVAL, LEAN
from test_proof_steps import record
from test_verification_cache import NEW, OLD, TARGET, CountingChecker, cached, request

URL = os.environ.get("MATHLAB_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(URL is None, reason="MATHLAB_TEST_DATABASE_URL not set")


@pytest.fixture(autouse=True)
def recorded_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Proof reports get a recorded answer, so no test needs the Lean image for them."""
    monkeypatch.setattr(server, "run_extraction", lambda *_: record())


def test_the_premise_index_is_off_unless_switched_on() -> None:
    env = {"MATHLAB_DATABASE_URL": "postgresql://db", "MATHLAB_DATA_DIR": "E:/data"}
    assert ServerConfig.from_env(env).premise_dir is None
    assert ServerConfig.from_env({**env, "MATHLAB_PREMISES": "off"}).premise_dir is None
    on = ServerConfig.from_env({**env, "MATHLAB_PREMISES": "on"})
    assert on.premise_dir == Path("E:/data") / "premises"
    with pytest.raises(ValueError, match="MATHLAB_PREMISES"):
        ServerConfig.from_env({**env, "MATHLAB_PREMISES": "yes"})


def test_config_reads_the_environment() -> None:
    config = ServerConfig.from_env(
        {"MATHLAB_DATABASE_URL": "postgresql://db", "MATHLAB_DATA_DIR": "E:/data"}
    )
    assert config.database_url == "postgresql://db"
    assert config.artifacts_dir == Path("E:/data") / "artifacts"
    assert config.cache_dir == Path("E:/data") / "verification-cache"
    assert config.lean_image == "mathlab-lean:latest"
    assert config.cli_version is None and config.model is None
    assert config.symbolic_images is None and config.numeric_image is None

    custom = ServerConfig.from_env(
        {
            "MATHLAB_DATABASE_URL": "postgresql://db",
            "MATHLAB_LEAN_IMAGE": "lean:test",
            "MATHLAB_CLAUDE_CLI_VERSION": "2.1.322",
            "MATHLAB_MODEL": "claude-haiku-5-5",
        }
    )
    assert (custom.lean_image, custom.cli_version, custom.model) == (
        "lean:test",
        "2.1.322",
        "claude-haiku-5-5",
    )


def test_semantic_retrieval_is_off_unless_a_model_is_named() -> None:
    env = {"MATHLAB_DATABASE_URL": "postgresql://db"}
    knowledge = PostgresKnowledgeStore("postgresql://db")
    off = ServerConfig.from_env({**env, "MATHLAB_EMBEDDING_MODEL": ""})
    assert off.embedding_model is None and off.ollama_url == "http://127.0.0.1:11434"
    assert server.semantic_index(off, knowledge) is None
    on = ServerConfig.from_env(
        {**env, "MATHLAB_EMBEDDING_MODEL": "bge-m3", "MATHLAB_OLLAMA_URL": "http://ollama:1"}
    )
    assert (on.embedding_model, on.ollama_url) == ("bge-m3", "http://ollama:1")
    assert server.semantic_index(on, knowledge) is not None


def test_config_reads_the_user_quota() -> None:
    config = ServerConfig.from_env(
        {
            "MATHLAB_DATABASE_URL": "postgresql://db",
            "MATHLAB_USER_MAX_COST": "2.5",
            "MATHLAB_USER_MAX_TOKENS": "100000",
        }
    )
    assert config.user_quota == UserQuota(max_cost=2.5, max_tokens=100_000)
    runtime = ServerConfig.from_env(
        {"MATHLAB_DATABASE_URL": "postgresql://db", "MATHLAB_USER_MAX_RUNTIME_SECONDS": " 3600 "}
    )
    assert runtime.user_quota == UserQuota(max_runtime_seconds=3600)
    blank = ServerConfig.from_env(
        {"MATHLAB_DATABASE_URL": "postgresql://db", "MATHLAB_USER_MAX_COST": " "}
    )
    assert blank.user_quota is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MATHLAB_USER_MAX_COST", "abc"),
        ("MATHLAB_USER_MAX_COST", "0"),
        ("MATHLAB_USER_MAX_COST", "-1"),
        ("MATHLAB_USER_MAX_COST", "nan"),
        ("MATHLAB_USER_MAX_COST", "inf"),
        ("MATHLAB_USER_MAX_TOKENS", "1.5"),
        ("MATHLAB_USER_MAX_RUNTIME_SECONDS", "0"),
    ],
)
def test_an_invalid_user_quota_stops_the_start(name: str, value: str) -> None:
    with pytest.raises(ValueError, match=name):
        ServerConfig.from_env({"MATHLAB_DATABASE_URL": "postgresql://db", name: value})


@pytest.mark.parametrize("env", [{}, {"MATHLAB_DATABASE_URL": ""}])
def test_config_requires_a_database(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="MATHLAB_DATABASE_URL"):
        ServerConfig.from_env(env)


def test_config_reads_the_images_of_the_computing_agents() -> None:
    env = {
        "MATHLAB_DATABASE_URL": "postgresql://db",
        "MATHLAB_SYMPY_IMAGE": "sympy:test",
        "MATHLAB_SMT_IMAGE": "smt:test",
        "MATHLAB_NUMERIC_IMAGE": "numeric:test",
    }
    config = ServerConfig.from_env(env)
    assert config.symbolic_images == ("sympy:test", "smt:test")
    assert config.numeric_image == "numeric:test"
    with pytest.raises(ValueError, match="MATHLAB_SMT_IMAGE must be set together"):
        ServerConfig.from_env({**env, "MATHLAB_SMT_IMAGE": ""})


def test_binds_to_localhost_by_default() -> None:
    args = parse_args([])
    assert (args.host, args.port) == (DEFAULT_HOST, 8000) == ("127.0.0.1", 8000)
    assert parse_args(["--host", "0.0.0.0", "--port", "9000"]).port == 9000


def test_main_serves_the_configured_app(monkeypatch: pytest.MonkeyPatch) -> None:
    served: dict[str, Any] = {}
    monkeypatch.setattr(server, "build_app", lambda config: ("app", config))
    monkeypatch.setattr(
        "uvicorn.run", lambda app, host, port: served.update(app=app, host=host, port=port)
    )
    main(["--port", "8123"], {"MATHLAB_DATABASE_URL": "postgresql://db"})
    assert served["host"] == "127.0.0.1" and served["port"] == 8123
    assert served["app"][1].database_url == "postgresql://db"
    assert served["app"][1].allowed_hosts == ("127.0.0.1",)


def test_main_allows_the_configured_hosts_and_the_bound_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served: dict[str, Any] = {}
    monkeypatch.setattr(server, "build_app", lambda config: config)
    monkeypatch.setattr("uvicorn.run", lambda app, host, port: served.update(config=app))
    env = {"MATHLAB_DATABASE_URL": "postgresql://db", "MATHLAB_ALLOWED_HOSTS": "Lab.Example"}
    main(["--host", "192.168.1.5"], env)
    assert served["config"].allowed_hosts == ("lab.example", "192.168.1.5")


def test_main_fails_without_a_database() -> None:
    with pytest.raises(ValueError, match="MATHLAB_DATABASE_URL"):
        main([], {})


def config(tmp_path: Path) -> ServerConfig:
    assert URL is not None
    return ServerConfig.from_env({"MATHLAB_DATABASE_URL": URL, "MATHLAB_DATA_DIR": str(tmp_path)})


def replay(task: GoldenTask | None) -> FakeModelAdapter:
    assert task is not None
    return FakeModelAdapter(REPLIES[task.id])


def replaying(tmp_path: Path) -> Any:
    return build_app(
        config(tmp_path),
        checker=lambda targets: SorryRejecting(),
        model=replay,
    )


@needs_db
def test_the_built_app_answers_the_configured_hosts(tmp_path: Path) -> None:
    configured = config(tmp_path).model_copy(update={"allowed_hosts": ("lab.example",)})
    app = build_app(configured, checker=lambda targets: SorryRejecting(), model=replay)
    with TestClient(app) as client:
        allowed = client.get(f"{API_PREFIX}/unknown", headers={"host": "lab.example:8000"})
        foreign = client.get(f"{API_PREFIX}/unknown", headers={"host": "evil.example"})
    assert (allowed.status_code, foreign.status_code) == (404, 403)


@needs_db
def test_the_built_app_serves_the_web_client(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<title>MathLab</title>", encoding="utf-8")
    app = build_app(
        config(tmp_path), checker=lambda targets: SorryRejecting(), model=replay, web_dist=dist
    )
    with TestClient(app) as client:
        page = client.get("/")
        health = client.get(f"{API_PREFIX}/health")
    assert (page.status_code, page.text) == (200, "<title>MathLab</title>")
    assert health.status_code == 200


def wait_for_event(
    read: Callable[[UUID], list[EventEnvelope]],
    run_id: str,
    event_type: str,
    *,
    count: int = 1,
    stalled_after: float = 60,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Wait until ``run_id`` has ``count`` events of ``event_type``.

    Only a run that stores no new event for ``stalled_after`` seconds fails. A limit on the total
    time fails on a busy machine, where storing the events of a correct run took longer than
    30 s (F-00.17).
    """
    seen, deadline = 0, clock() + stalled_after
    while True:
        types = [e.type for e in read(UUID(run_id))]
        if types.count(event_type) >= count:
            return
        if len(types) > seen:
            seen, deadline = len(types), clock() + stalled_after
        assert clock() < deadline, f"no {event_type}, run stalled after {types}"
        time.sleep(0.05)


def test_waiting_for_an_event_fails_only_when_the_run_stalls() -> None:
    now = 0.0

    def read(run_id: UUID) -> list[Any]:
        """One more event every 20 s, at most four."""
        nonlocal now
        now += 20
        names = ["run.created", "agent.started", "run.completed", CREATED]
        return [SimpleNamespace(type=name) for name in names[: int(now // 20)]]

    run_id = str(uuid4())
    wait_for_event(read, run_id, CREATED, stalled_after=30, clock=lambda: now)
    assert now == 80
    with pytest.raises(AssertionError, match=r"no proof.completed, run stalled after .*created"):
        wait_for_event(read, run_id, "proof.completed", stalled_after=30, clock=lambda: now)


@needs_db
def test_server_passes_the_configured_engines_to_its_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: list[dict[str, Any]] = []

    class Recording(RunLauncher):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            built.append(kwargs)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(server, "RunLauncher", Recording)
    plain = config(tmp_path)
    build_app(plain, checker=lambda targets: SorryRejecting())
    assert built[0]["symbolic"] is None and built[0]["numeric"] is None
    images = {"symbolic_images": ("sympy:test", "smt:test"), "numeric_image": "numeric:test"}
    build_app(plain.model_copy(update=images), checker=lambda targets: SorryRejecting())
    cas, smt = built[1]["symbolic"]
    assert isinstance(cas, SymPyEngine) and isinstance(smt, SmtEngine)
    assert isinstance(built[1]["numeric"], NumericEngine)


@needs_db
def test_runs_survive_a_server_restart(tmp_path: Path) -> None:
    with TestClient(replaying(tmp_path)) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]
        # COMPLETED is visible before the report, the last event of the run, is stored in the
        # background, so wait for that event; otherwise ``before`` may miss it.
        store = PostgresEventStore(config(tmp_path).database_url)
        wait_for_event(store.read, run_id, CREATED)
        before = client.get(f"{API_PREFIX}/runs/{run_id}").json()

    with TestClient(replaying(tmp_path)) as restarted:
        runs = restarted.get(f"{API_PREFIX}/runs")
        assert runs.status_code == 200
        assert run_id in {r["run_id"] for r in runs.json()["runs"]}
        after = restarted.get(f"{API_PREFIX}/runs/{run_id}").json()
    assert after == before


@needs_db
def test_a_run_of_an_earlier_server_is_post_processed_by_a_workflow(tmp_path: Path) -> None:
    store = PostgresEventStore(config(tmp_path).database_url)
    with TestClient(replaying(tmp_path)) as client:
        source = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()
        wait_for_event(store.read, source["run_id"], CREATED)
    before = store.read(UUID(source["run_id"]))

    with TestClient(replaying(tmp_path)) as client:
        body = {"workflow": "post_processing", "source_run_id": source["run_id"]}
        started = client.post(f"{API_PREFIX}/workflow-runs", json=body)
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]
        wait_for_event(store.read, run_id, "run.postprocessed")
    events = store.read(UUID(run_id))
    recorded: list[Any] = [
        e.payload["result"] for e in events if e.type == "run.postprocessing.recorded"
    ]
    assert len(recorded) == 6
    assert recorded[-1]["step"] == "report" and recorded[-1]["version"] == 1
    # The first server had done all of it already.
    assert store.read(UUID(source["run_id"])) == before


@needs_db
def test_extracted_lemmas_reach_the_graph_of_the_server_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server has the extraction and finds what it extracted before (F-25.08)."""
    name = f"lemma_{uuid4().hex}"
    candidate = LemmaCandidate(name, f"theorem {name} (a : Nat) : a = a", "by rfl")
    monkeypatch.setattr(
        workflow_lemmas,
        "extract_lemmas",
        lambda *_, **__: ExtractedLemmas((candidate,), (), 0),
    )
    database = config(tmp_path).database_url
    store, graph = PostgresEventStore(database), PostgresKnowledgeStore(database)
    found: list[Any] = []
    with TestClient(replaying(tmp_path)) as client:
        source = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()
        wait_for_event(store.read, source["run_id"], CREATED)
        for _ in range(2):
            body = {"workflow": "lemma_extraction", "source_run_id": source["run_id"]}
            started = client.post(f"{API_PREFIX}/workflow-runs", json=body)
            assert started.status_code == 202, started.text
            wait_for_event(store.read, started.json()["run_id"], "run.postprocessed")
            events = store.read(UUID(started.json()["run_id"]))
            found += [
                e.payload["result"]
                for e in events
                if e.type == "run.postprocessing.recorded" and "lemmas" in str(e.payload)
            ]
    first, second = [f for f in found if f["step"] == "lemmas"]
    [lemma] = first["lemmas"]
    [entry] = graph.search(name=name)
    assert str(entry.object_id) == lemma["lemma_id"]
    [edge] = graph.edges_from(entry.object_id)
    assert str(edge.to_object_id) == lemma["origin_entry_id"]
    assert not second["lemmas"] and [p["reason"] for p in second["passed_over"]] == ["KNOWN"]


@needs_db
@pytest.mark.parametrize("extra", [{}, {"MATHLAB_CLAUDE_CLI_VERSION": "2.1.322"}])
def test_starting_a_run_without_a_model_is_refused_before_any_event(
    tmp_path: Path, extra: dict[str, str]
) -> None:
    assert URL is not None
    env = {"MATHLAB_DATABASE_URL": URL, "MATHLAB_DATA_DIR": str(tmp_path), **extra}
    app = build_app(ServerConfig.from_env(env))
    with TestClient(app, raise_server_exceptions=False) as client:
        count = len(client.get(f"{API_PREFIX}/runs").json()["runs"])
        refused = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        assert refused.status_code == 503, refused.text
        assert "MATHLAB_CLAUDE_CLI_VERSION" in refused.json()["message"]
        assert len(client.get(f"{API_PREFIX}/runs").json()["runs"]) == count


@needs_db
def test_own_problem_is_proved_without_a_model_across_a_restart(tmp_path: Path) -> None:
    def app() -> Any:
        return build_app(config(tmp_path), checker=lambda targets: SorryRejecting())

    with TestClient(app()) as client:
        problem_id = client.post(f"{API_PREFIX}/problems", json=LEAN).json()["problem_id"]
        start = {"problem_id": problem_id, "proposals_only": True}
        assert client.post(f"{API_PREFIX}/runs", json=start).status_code == 409
        r = client.post(f"{API_PREFIX}/problems/{problem_id}/fidelity-reviews", json=APPROVAL)
        assert r.status_code == 201, r.text
    with TestClient(app()) as client:
        started = client.post(f"{API_PREFIX}/runs", json=start)
        assert started.status_code == 202, started.text
        run_id = started.json()["run_id"]
        run = f"{API_PREFIX}/runs/{run_id}"
        verdict = client.post(f"{run}/proposals", json={"proof": "by omega"}).json()
        assert verdict["status"] == "VERIFIED"
        store = PostgresEventStore(config(tmp_path).database_url)
        wait_for_event(store.read, run_id, CREATED)
        assert client.get(run).json()["status"] == "COMPLETED"
        report = ProofReport.model_validate_json(client.get(f"{run}/reports/1").content)
    # The report combines the problem register, the run and the archive (F-13.04).
    [proof] = report.content.proofs
    assert report.content.problem.original_text == LEAN["content"]
    assert proof.proof_code == "by omega" and proof.verification.archive_confirms
    assert proof.derivation is not None and report.content.notes == ()


@needs_db
def test_a_proof_proposed_after_the_run_ended_is_stored_and_indexed(tmp_path: Path) -> None:
    app = build_app(
        config(tmp_path),
        checker=lambda targets: SorryRejecting(),
        model=lambda task: FakeModelAdapter(["by\n  sorry"]),
    )
    store = PostgresEventStore(config(tmp_path).database_url)
    with TestClient(app) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = started.json()["run_id"]
        wait_for_event(store.read, run_id, "run.postprocessed")
        url = f"{API_PREFIX}/runs/{run_id}/proposals"
        assert client.post(url, json={"proof": "by omega"}).json()["status"] == "VERIFIED"
        [update] = [e for e in store.read(UUID(run_id)) if e.type == "knowledge.updated"]
        assert update.payload["entity_type"] == "Theorem"
        knowledge = PostgresKnowledgeStore(config(tmp_path).database_url)
        theorem_id = UUID(str(update.payload["entity_id"]))
        theorem = knowledge.get(theorem_id)
        assert theorem is not None and theorem.source_id == UUID(run_id)
        statement = knowledge.statement(theorem_id)
        assert statement is not None
        # The search of the server reads the same store (F-14.08).
        query: dict[str, str | int] = {"goal": statement, "limit": 50}
        found = client.get(f"{API_PREFIX}/knowledge/search", params=query)
    assert found.status_code == 200, found.text
    offered = {
        object_id
        for hit in found.json()["usable"]
        for object_id in (hit["entry"]["object_id"], *hit["duplicates"])
    }
    assert str(theorem_id) in offered


@needs_db
def test_a_proof_proposed_after_the_run_ended_is_reported_without_a_restart(
    tmp_path: Path,
) -> None:
    app = build_app(
        config(tmp_path),
        checker=lambda targets: SorryRejecting(),
        model=lambda task: FakeModelAdapter(["by\n  sorry"]),
    )
    store = PostgresEventStore(config(tmp_path).database_url)
    with TestClient(app) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = started.json()["run_id"]
        run = f"{API_PREFIX}/runs/{run_id}"
        wait_for_event(store.read, run_id, "run.postprocessed")
        assert client.get(f"{run}/reports/1").status_code == 404
        reports = []
        for version, proof_code in enumerate(("by omega", "by decide"), start=1):
            verdict = client.post(f"{run}/proposals", json={"proof": proof_code}).json()
            assert verdict["status"] == "VERIFIED"
            wait_for_event(store.read, run_id, CREATED, count=version)
            body = client.get(f"{run}/reports/{version}").content
            reports.append(ProofReport.model_validate_json(body))
    first, second = reports
    assert [p.proof_code for p in first.content.proofs] == ["by omega"]
    assert [p.proof_code for p in second.content.proofs] == ["by omega", "by decide"]
    assert second.previous_report_id == first.report_id


class Hanging:
    """Model whose call never returns, so the run is still active when the server stops."""

    def __init__(self, task: Any) -> None:
        self._inner = FakeModelAdapter(REPLIES[task.id])

    @property
    def info(self) -> Any:
        return self._inner.info

    async def complete(self, request: Any, ctx: Any) -> Any:
        await asyncio.Event().wait()


@needs_db
def test_a_run_active_at_shutdown_is_closed_at_the_next_start(tmp_path: Path) -> None:
    app = build_app(
        config(tmp_path),
        checker=lambda targets: SorryRejecting(),
        model=Hanging,
    )
    with TestClient(app) as client:
        started = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM})
        run_id = started.json()["run_id"]
        store = PostgresEventStore(config(tmp_path).database_url)
        # Wait for the hanging model call: an agent cancelled before its first step cannot write
        # its own CANCELLED, recovery would add it.
        wait_for_event(store.read, run_id, "agent.tool.called")
        assert client.get(f"{API_PREFIX}/runs/{run_id}").json()["status"] == "RUNNING"
    before = store.read(UUID(run_id))
    assert "run.completed" not in {e.type for e in before}
    # The stopping server stored the end of the agent itself, recovery adds only the run's end.
    ended = [e.payload["status"] for e in before if e.type == "agent.status.changed"]
    assert ended[-1:] == ["CANCELLED"]

    with TestClient(replaying(tmp_path)) as restarted:
        detail = restarted.get(f"{API_PREFIX}/runs/{run_id}").json()
        commanded = restarted.post(
            f"{API_PREFIX}/runs/{run_id}/commands",
            json={
                "command_id": str(uuid4()),
                "type": "run.pause",
                "run_id": run_id,
                "requested_by": "test",
                "expected_state_version": detail["state_version"],
            },
        )
    after = store.read(UUID(run_id))
    assert detail["status"] == "FAILED"
    assert after[: len(before)] == before
    assert [e.sequence for e in after] == list(range(1, len(after) + 1))
    closing = after[len(before)]
    assert closing.type == "run.completed"
    assert closing.payload == {"final_status": "FAILED", "stop_reason": "BACKEND_RESTART"}
    assert commanded.status_code == 409, commanded.text


def test_checker_versions_come_from_toolchain_and_lake_manifest(tmp_path: Path) -> None:
    assert server.checker_versions(tmp_path).library_versions == {}
    (tmp_path / "lean").mkdir()
    (tmp_path / "lean" / "lake-manifest.json").write_text(
        '{"packages": [{"name": "mathlib", "rev": "abc123"}]}', encoding="utf-8"
    )
    versions = server.checker_versions(tmp_path)
    assert versions.toolchain == TOOLCHAIN
    assert versions.library_versions == {"Mathlib": "abc123"}


def lake_manifest(path: Path, mathlib: str) -> Path:
    path.write_text(
        '{"version": "1.1.0", "packages": [{"name": "mathlib", "rev": "' + mathlib + '"}]}',
        encoding="utf-8",
    )
    return path


def test_start_rechecks_entries_of_an_older_mathlib_and_logs_the_report(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    cache = VerificationCache(tmp_path / "cache")
    before = dependencies_from_manifest(lake_manifest(tmp_path / "old.json", "a" * 40))
    after = dependencies_from_manifest(lake_manifest(tmp_path / "new.json", "c" * 40))
    old = cached(CountingChecker(), store, cache, request(), before)
    lookups: list[Any] = []

    def factory(targets: Any) -> CountingChecker:
        lookups.append(targets(TARGET.id))
        return CountingChecker()

    with caplog.at_level(logging.INFO, logger="mathlab.server"):
        report = server.revalidate_on_start(cache, store, factory, after)
    assert report is not None and report.marked == (old.key,)
    [item] = report.rechecked
    assert item.new_result is not None and report.failed == ()
    assert lookups == [TARGET]  # the target comes from the archive of the old check
    assert cache.revalidation_due() == []
    assert "revalidation: 1 marked, 1 rechecked, 0 changed, 0 failed" in caplog.text
    # The next start finds nothing to do.
    again = server.revalidate_on_start(cache, store, factory, after)
    assert again is not None and again.marked == () and again.rechecked == ()


def test_start_logs_changed_and_failed_rechecks_as_warnings(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    cache = VerificationCache(tmp_path / "cache")
    changed = cached(CountingChecker(), store, cache, request("by simp"), OLD)
    failing = cached(CountingChecker(), store, cache, request("by omega"), OLD)

    class NewVersion(CountingChecker):
        """Rejects ``by simp`` and cannot elaborate ``by omega`` any more."""

        async def check_outcome(self, request: Any, ctx: Any) -> Any:
            if "omega" in request.proof_code:
                raise EngineFailureError("elaboration failed", failure_code=FailureCode.TYPE_ERROR)
            return await super().check_outcome(
                request.model_copy(update={"proof_code": "by sorry"}), ctx
            )

    with caplog.at_level(logging.INFO, logger="mathlab.server"):
        report = server.revalidate_on_start(cache, store, lambda targets: NewVersion(), NEW)
    assert report is not None
    assert [r.old_key for r in report.changed] == [changed.key]
    assert [r.old_key for r in report.failed] == [failing.key]
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(f"changed verdict of {changed.key}" in w for w in warnings)
    assert any("complete -> incomplete" in w for w in warnings)
    assert any(f"failed for {failing.key}" in w and "elaboration failed" in w for w in warnings)
    assert [e.key for e in cache.revalidation_due()] == [failing.key]  # retried next start


def test_start_without_a_checker_keeps_the_entries_due(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    cache = VerificationCache(tmp_path / "cache")
    old = cached(CountingChecker(), store, cache, request(), OLD)
    down = CountingChecker(EngineUnavailableError("docker is not running"))
    with caplog.at_level(logging.WARNING, logger="mathlab.server"):
        assert server.revalidate_on_start(cache, store, lambda targets: down, NEW) is None
    assert "revalidation postponed" in caplog.text and "docker is not running" in caplog.text
    assert [e.key for e in cache.revalidation_due()] == [old.key]


def test_cache_is_off_without_a_readable_lake_manifest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="mathlab.server"):
        assert server.current_dependencies(tmp_path / "missing.json") is None
    assert "verification cache off" in caplog.text
    deps = server.current_dependencies(lake_manifest(tmp_path / "lake.json", "a" * 40))
    assert deps is not None and deps.packages == {"mathlib": "a" * 40}


@needs_db
def test_server_start_revalidates_the_cache_after_a_mathlib_change(tmp_path: Path) -> None:
    settings = config(tmp_path)
    store = FileSystemArtifactStore(settings.artifacts_dir)
    cache = VerificationCache(settings.cache_dir)
    old = cached(CountingChecker(), store, cache, request(), OLD)
    manifest = lake_manifest(tmp_path / "lake.json", "c" * 40)
    checker = CountingChecker()
    build_app(settings, checker=lambda targets: checker, lake_manifest=manifest)
    assert checker.calls == 1
    [entry] = [e for e in cache.entries() if e.key == old.key]
    assert entry.revalidate and entry.superseded_by is not None
    assert cache.revalidation_due() == []


@needs_db
def test_runs_reference_the_profile_version_they_started_with(tmp_path: Path) -> None:
    assert URL is not None
    models = (f"model-{uuid4()}", f"model-{uuid4()}")

    def start(model: str) -> dict[str, Any]:
        # A change from the UI (F-15.12) before the start; the environment no longer
        # overrides the current version (F-15.22).
        cfg = config(tmp_path).model_copy(update={"model": "environment", "cli_version": "1.0"})
        PostgresProfileStore(URL).save(
            server.DEFAULT_PROFILE,
            server.server_profile(cfg).model_copy(update={"model": model}),
            datetime.now(UTC),
        )
        app = build_app(
            cfg,
            checker=lambda targets: SorryRejecting(),
            model=replay,
        )
        with TestClient(app) as client:
            run_id = client.post(f"{API_PREFIX}/runs", json={"golden_task_id": ODD_SUM}).json()[
                "run_id"
            ]
            wait_for_event(PostgresEventStore(URL).read, run_id, "run.completed")
            detail = client.get(f"{API_PREFIX}/runs/{run_id}").json()
            assert detail["status"] == "COMPLETED"
            return {"run_id": run_id, "created": detail}

    first = start(models[0])
    second = start(models[1])
    old, new = first["created"]["created"]["profile"], second["created"]["created"]["profile"]
    assert old["name"] == new["name"] == server.DEFAULT_PROFILE
    assert new["version"] == old["version"] + 1

    with TestClient(replaying(tmp_path)) as client:
        again = client.get(f"{API_PREFIX}/runs/{first['run_id']}").json()
    assert again["created"]["profile"] == old
    profiles = PostgresProfileStore(URL)
    assert profiles.resolve(ProfileRef.model_validate(old)).profile.model == models[0]
    assert profiles.resolve(ProfileRef.model_validate(new)).profile.model == models[1]


@needs_db
def test_server_refuses_a_run_start_over_the_configured_user_quota(tmp_path: Path) -> None:
    cfg = config(tmp_path).model_copy(update={"user_quota": UserQuota(max_cost=0.0001)})
    app = build_app(cfg, checker=lambda targets: SorryRejecting(), model=replay)
    with TestClient(app) as client:
        body = {"golden_task_id": ODD_SUM, "max_cost": 1.0}
        refused = client.post(f"{API_PREFIX}/runs", json=body)
    assert refused.status_code == 403
    assert "cost" in refused.json()["message"]
