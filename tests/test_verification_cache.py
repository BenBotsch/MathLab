"""Verification cache and revalidation (F-04.09).

The container test runs only when ``MATHLAB_TEST_LEAN_IMAGE`` names the Lean image.
"""

import asyncio
import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    EngineTimeoutError,
    FailureCode,
    RequestContext,
    VerificationEngine,
    VerifyRequest,
)
from mathlab.core.epistemic import is_complete
from mathlab.core.target import ConfirmedStatement, statement_hash
from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    TOOLCHAIN,
    AxiomPolicy,
    CheckOutcome,
    LeanChecker,
    classify_axioms,
    lean_source,
    response_from,
)
from mathlab.engines.sandbox import SandboxResult
from mathlab.engines.verification_archive import load_manifest
from mathlab.engines.verification_cache import (
    CachedCheck,
    CachedChecker,
    Dependencies,
    VerificationCache,
    cache_key,
    dependencies_from_manifest,
)
from mathlab.storage.artifacts import FileSystemArtifactStore

IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
NOW = datetime(2026, 11, 26, tzinfo=UTC)
STATEMENT = "theorem t (n : Nat) : n + 0 = n"
MARKER = "MATHLAB-AXIOMS-test"
REPO = Path(__file__).resolve().parents[1]
OLD = Dependencies(toolchain=TOOLCHAIN, packages={"mathlib": "a" * 40, "batteries": "b" * 40})
NEW = Dependencies(toolchain=TOOLCHAIN, packages={"mathlib": "c" * 40, "batteries": "b" * 40})


def confirmed(statement: str = STATEMENT) -> ConfirmedStatement:
    imports = ("Mathlib",)
    return ConfirmedStatement(
        id=uuid4(),
        version=1,
        created_at=NOW,
        problem_id=uuid4(),
        formal_statement_id=uuid4(),
        lean_code=statement,
        imports=imports,
        toolchain=TOOLCHAIN,
        statement_hash=statement_hash(statement, imports, TOOLCHAIN),
    )


TARGET = confirmed()


def request(proof: str = "by simp", target: ConfirmedStatement = TARGET) -> VerifyRequest:
    return VerifyRequest(
        statement_id=target.id,
        statement_hash=target.statement_hash,
        lean_code=target.lean_code,
        proof_code=proof,
    )


class CountingChecker(LeanChecker):
    """Canned Lean run without Docker; counts the checks and can fail."""

    def __init__(self, error: Exception | None = None) -> None:
        super().__init__("unused")
        self.calls = 0
        self.error = error

    def matches_target(self, request: VerifyRequest) -> bool:
        return True  # like check_outcome, which accepts every statement

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        self.calls += 1
        if self.error is not None:
            raise self.error
        axiom = "sorryAx" if "sorry" in request.proof_code else "propext"
        result = SandboxResult(
            exit_code=0,
            stdout=f"{MARKER}\n't' depends on axioms: [{axiom}]\n",
            stderr="",
            timed_out=False,
            failure_class=None,
        )
        axioms = classify_axioms("t", [axiom], AxiomPolicy())
        return CheckOutcome(
            target=TARGET,
            request=request,
            image="unused",
            limits=DEFAULT_LIMITS,
            policy=AxiomPolicy(),
            marker=MARKER,
            source=lean_source(request, TARGET.imports, MARKER),
            result=result,
            response=response_from(result, EngineInfo(name="lean", version="v4.36.0"), axioms),
            axioms=axioms,
        )


def ctx() -> RequestContext:
    return RequestContext(trace_id=uuid4(), idempotency_key="k", timeout_seconds=300)


@pytest.fixture
def store(tmp_path: Path) -> FileSystemArtifactStore:
    return FileSystemArtifactStore(tmp_path / "artifacts")


@pytest.fixture
def cache(tmp_path: Path) -> VerificationCache:
    return VerificationCache(tmp_path / "cache")


def cached(
    checker: LeanChecker,
    store: FileSystemArtifactStore,
    cache: VerificationCache,
    req: VerifyRequest,
    deps: Dependencies = OLD,
) -> CachedCheck:
    front = CachedChecker(checker, store, cache, deps)
    return asyncio.run(front.check(req, ctx(), result_id=uuid4(), created_at=NOW))


def key(req: VerifyRequest, deps: Dependencies = OLD, **changes: object) -> str:
    settings: dict[str, object] = {
        "checker_version": "v4.36.0",
        "policy": AxiomPolicy(),
        "fresh_recheck": False,
    }
    settings.update(changes)
    return cache_key(req, deps, **settings)  # type: ignore[arg-type]


def test_key_covers_statement_proof_toolchain_and_dependencies() -> None:
    base = key(request())
    assert key(request()) == base and base.startswith("sha256:")
    other = confirmed("theorem t (n : Nat) : 0 + n = n")
    assert key(request(target=other)) != base
    assert key(request("by omega")) != base
    assert key(request(), NEW) != base
    assert key(request(), OLD.model_copy(update={"toolchain": "leanprover/lean4:v4.37.0"})) != base
    assert key(request(), checker_version="v4.37.0") != base
    assert key(request(), fresh_recheck=True) != base
    assert key(request(), policy=AxiomPolicy(allowed=frozenset({"propext"}))) != base


def test_identical_request_is_answered_from_cache(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    first = cached(checker, store, cache, request())
    second = cached(checker, store, cache, request())
    assert (first.hit, second.hit) == (False, True)
    assert checker.calls == 1
    assert second.result == first.result and is_complete(second.result)
    assert load_manifest(store, second.result).proof_code == "by simp"


def test_rejected_result_is_cached_too(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    first = cached(checker, store, cache, request("by sorry"))
    assert cached(checker, store, cache, request("by sorry")).hit
    assert not is_complete(first.result) and checker.calls == 1


def test_different_proof_or_version_is_a_miss(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    cached(checker, store, cache, request())
    assert not cached(checker, store, cache, request("by omega")).hit
    assert not cached(checker, store, cache, request(), NEW).hit
    assert checker.calls == 3


def test_failed_check_is_not_cached(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    with pytest.raises(EngineTimeoutError):
        cached(CountingChecker(EngineTimeoutError("limits")), store, cache, request())
    assert list(cache.entries()) == []


def test_entry_with_missing_archive_is_checked_again(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    first = cached(checker, store, cache, request())
    assert first.result.archive_artifact is not None
    store.path_of(first.result.archive_artifact).unlink()
    assert not cached(checker, store, cache, request()).hit
    assert checker.calls == 2


def test_version_change_marks_affected_results_for_revalidation(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    old = cached(checker, store, cache, request())
    current = cached(checker, store, cache, request("by omega"), NEW)
    marked = cache.mark_revalidation(NEW)
    assert [entry.key for entry in marked] == [old.key]
    assert [entry.result.id for entry in cache.revalidation_due()] == [old.result.id]
    assert cache.mark_revalidation(NEW) == []  # already marked
    # A marked entry is not served, even under its old dependencies; the current one still is.
    assert not cached(checker, store, cache, request()).hit
    assert cached(checker, store, cache, request("by omega"), NEW).hit
    assert current.key not in {entry.key for entry in cache.revalidation_due()}


def test_revalidated_check_clears_the_mark(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    cached(checker, store, cache, request())
    cache.mark_revalidation(NEW)
    cached(checker, store, cache, request())  # check again under the old key
    assert cache.revalidation_due() == []


class TargetedChecker(CountingChecker):
    """Canned Lean run with the real goal match against its own targets."""

    def __init__(self, *targets: ConfirmedStatement) -> None:
        super().__init__()
        self._targets = {t.id: t for t in targets}.get

    def matches_target(self, request: VerifyRequest) -> bool:
        return LeanChecker.matches_target(self, request)

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        if not self.matches_target(request):
            raise EngineFailureError("goal mismatch", FailureCode.SEMANTIC_MISMATCH)
        return await super().check_outcome(request, ctx)


def test_shared_cache_serves_only_checkers_that_know_the_target(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    lemmas, goals = TargetedChecker(TARGET), TargetedChecker(confirmed("theorem g : 1 = 1"))
    cached(lemmas, store, cache, request())
    assert cached(lemmas, store, cache, request()).hit
    with pytest.raises(EngineFailureError, match="goal mismatch"):
        cached(goals, store, cache, request())
    with pytest.raises(EngineFailureError, match="goal mismatch"):
        cached(CachelessTargets(), store, cache, request())


class CachelessTargets(TargetedChecker):
    """Checker without any target lookup; it must refuse a hit too."""

    def __init__(self) -> None:
        super().__init__()
        self._targets = None


class MeasuredChecker(CountingChecker):
    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        outcome = await super().check_outcome(request, ctx)
        response = outcome.response.model_copy(update={"cpu_seconds": 2.5})
        return outcome.model_copy(update={"response": response})


@pytest.mark.parametrize("proof", ["by simp", "by sorry"])
def test_verify_repeats_the_response_without_cpu_time(
    store: FileSystemArtifactStore, cache: VerificationCache, proof: str
) -> None:
    checker = MeasuredChecker()
    front = CachedChecker(checker, store, cache, OLD, clock=lambda: NOW)
    assert isinstance(front, VerificationEngine) and front.info == checker.info
    first = asyncio.run(front.verify(request(proof), ctx()))
    second = asyncio.run(front.verify(request(proof), ctx()))
    assert checker.calls == 1 and first.cpu_seconds == 2.5
    assert second == first.model_copy(update={"cpu_seconds": None})
    [entry] = cache.entries()
    assert entry.result.created_at == NOW


def test_verdict_survives_a_failed_cache_write(
    store: FileSystemArtifactStore,
    cache: VerificationCache,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def locked(entry: object) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(cache, "put", locked)
    assert is_complete(cached(CountingChecker(), store, cache, request()).result)
    assert "not written" in caplog.text and list(cache.entries()) == []


def test_unreadable_entry_is_a_miss(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    first = cached(checker, store, cache, request())
    digest = first.key.removeprefix("sha256:")
    (cache.root / digest[:2] / f"{digest}.json").write_text("{", encoding="utf-8")
    assert not cached(checker, store, cache, request()).hit
    with pytest.raises(ValueError):
        cache.get("md5:x")


def test_dependencies_are_read_from_the_lake_manifest(tmp_path: Path) -> None:
    deps = dependencies_from_manifest(REPO / "lean" / "lake-manifest.json")
    assert deps.toolchain == TOOLCHAIN and len(deps.packages["mathlib"]) == 40
    broken = tmp_path / "lake-manifest.json"
    broken.write_text(json.dumps({"packages": [{"name": "mathlib"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        dependencies_from_manifest(broken)
    with pytest.raises(ValueError):
        dependencies_from_manifest(tmp_path / "missing.json")


@pytest.mark.skipif(IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_container_second_identical_check_skips_lean(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    assert IMAGE is not None
    checker = LeanChecker(IMAGE, targets={TARGET.id: TARGET}.get)
    deps = dependencies_from_manifest(REPO / "lean" / "lake-manifest.json")
    first = cached(checker, store, cache, request(), deps)
    assert is_complete(first.result), first.result.messages
    second = cached(checker, store, cache, request(), deps)
    assert second.hit and second.result == first.result


def test_put_repeats_a_refused_rename(
    store: FileSystemArtifactStore, cache: VerificationCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached(CountingChecker(), store, cache, request())
    [entry] = cache.entries()
    rename, refusals = os.replace, [PermissionError("open"), PermissionError("open")]

    def refuse_twice(source: Path, target: Path) -> None:
        if refusals:
            raise refusals.pop()
        rename(source, target)

    monkeypatch.setattr(os, "replace", refuse_twice)

    cache.put(entry.model_copy(update={"revalidate": True}))

    assert refusals == []
    [stored] = cache.entries()
    assert stored.revalidate
    assert not list(cache.root.rglob(".tmp-*"))


def test_put_gives_up_on_a_rename_that_stays_refused(
    store: FileSystemArtifactStore, cache: VerificationCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached(CountingChecker(), store, cache, request())
    [entry] = cache.entries()
    calls: list[Path] = []

    def refuse(source: Path, target: Path) -> None:
        calls.append(target)
        raise PermissionError("access denied")

    monkeypatch.setattr(os, "replace", refuse)

    with pytest.raises(PermissionError):
        cache.put(entry)
    assert len(calls) > 1
    assert not list(cache.root.rglob(".tmp-*"))


def test_concurrent_writers_and_readers_of_one_entry_all_succeed(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    cached(CountingChecker(), store, cache, request())
    [entry] = cache.entries()
    errors: list[Exception] = []

    def use() -> None:
        try:
            for _ in range(50):
                cache.put(entry)
                assert cache.get(entry.key) == entry
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=use) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert cache.get(entry.key) == entry


def test_a_replacement_waits_for_a_read_of_the_same_process(
    store: FileSystemArtifactStore, cache: VerificationCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached(CountingChecker(), store, cache, request())
    [entry] = cache.entries()
    reading, release, replaced = threading.Event(), threading.Event(), threading.Event()
    read, replace = Path.read_bytes, os.replace

    def held_read(path: Path) -> bytes:
        reading.set()
        assert release.wait(10)
        return read(path)

    def seen_replace(source: Path, target: Path) -> None:
        replaced.set()
        replace(source, target)

    monkeypatch.setattr(Path, "read_bytes", held_read)
    monkeypatch.setattr(os, "replace", seen_replace)
    reader = threading.Thread(target=cache.get, args=(entry.key,))
    writer = threading.Thread(target=cache.put, args=(entry,))
    reader.start()
    assert reading.wait(10)
    writer.start()
    overlapped = replaced.wait(0.5)
    release.set()
    reader.join()
    writer.join()

    assert not overlapped
    assert replaced.is_set()


def test_a_refused_read_or_delete_is_repeated(
    store: FileSystemArtifactStore, cache: VerificationCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached(CountingChecker(), store, cache, request())
    [entry] = cache.entries()
    read, unlink = Path.read_bytes, Path.unlink
    refused: set[str] = set()

    def read_later(path: Path) -> bytes:
        if "read" not in refused:
            refused.add("read")
            raise PermissionError("being replaced")
        return read(path)

    def unlink_later(path: Path, missing_ok: bool = False) -> None:
        if "unlink" not in refused:
            refused.add("unlink")
            raise PermissionError("open")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "read_bytes", read_later)
    assert cache.get(entry.key) == entry
    monkeypatch.setattr(Path, "unlink", unlink_later)
    assert cache.discard({entry.result.id}) == 1

    assert refused == {"read", "unlink"}
    assert list(cache.entries()) == []
