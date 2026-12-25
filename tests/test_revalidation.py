"""Revalidation run after a version change (F-04.15)."""

import asyncio
from pathlib import Path

import pytest

from mathlab.core.contracts import EngineFailureError, EngineUnavailableError, FailureCode
from mathlab.core.epistemic import is_complete
from mathlab.engines.revalidation import RevalidationReport, revalidate
from mathlab.engines.verification_archive import load_manifest
from mathlab.engines.verification_cache import (
    CachedChecker,
    Dependencies,
    VerificationCache,
    dependencies_from_manifest,
)
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_verification_cache import (
    NEW,
    NOW,
    OLD,
    CountingChecker,
    cached,
    ctx,
    request,
)


@pytest.fixture
def store(tmp_path: Path) -> FileSystemArtifactStore:
    return FileSystemArtifactStore(tmp_path / "artifacts")


@pytest.fixture
def cache(tmp_path: Path) -> VerificationCache:
    return VerificationCache(tmp_path / "cache")


def run(
    checker: CountingChecker,
    store: FileSystemArtifactStore,
    cache: VerificationCache,
    deps: Dependencies = NEW,
) -> RevalidationReport:
    front = CachedChecker(checker, store, cache, deps)
    return asyncio.run(revalidate(front, ctx(), created_at=NOW))


def test_version_change_is_marked_and_rechecked_without_manual_call(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    old = cached(checker, store, cache, request())
    report = run(checker, store, cache)
    assert report.marked == (old.key,)
    [item] = report.rechecked
    assert item.old_key == old.key and item.new_key not in (None, old.key)
    assert item.new_result is not None and item.new_result.id != old.result.id
    assert not item.changed and report.changed == () and report.failed == ()
    assert checker.calls == 2
    # Old result and archive are kept; the new check is cached under the new version.
    load_manifest(store, old.result)
    assert cached(checker, store, cache, request(), NEW).hit
    assert cache.revalidation_due() == []
    # A second run finds nothing to do.
    again = run(checker, store, cache)
    assert again.marked == () and again.rechecked == () and checker.calls == 2


def test_report_names_changed_verdicts(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    checker = CountingChecker()
    accepted = cached(checker, store, cache, request())
    cached(checker, store, cache, request("by omega"))

    class Broken(CountingChecker):
        """The new version rejects ``by simp``."""

        async def check_outcome(self, req, c):  # type: ignore[no-untyped-def]
            if req.proof_code == "by simp":
                req = req.model_copy(update={"proof_code": "sorry"})
            return await super().check_outcome(req, c)

    report = run(Broken(), store, cache)
    assert len(report.rechecked) == 2
    [changed] = report.changed
    assert changed.old_key == accepted.key
    assert is_complete(changed.old_result) and changed.new_result is not None
    assert not is_complete(changed.new_result)


def test_failed_recheck_stays_due(store: FileSystemArtifactStore, cache: VerificationCache) -> None:
    cached(CountingChecker(), store, cache, request())
    error = EngineFailureError("no elaboration", failure_code=FailureCode.TYPE_ERROR)
    report = run(CountingChecker(error), store, cache)
    [item] = report.failed
    assert item.new_result is None and item.error
    assert len(cache.revalidation_due()) == 1
    with pytest.raises(EngineUnavailableError):
        run(CountingChecker(EngineUnavailableError("no docker")), store, cache)
    assert run(CountingChecker(), store, cache).failed == ()
    assert cache.revalidation_due() == []


def test_entry_without_request_is_rebuilt_from_the_archive(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    old = cached(CountingChecker(), store, cache, request())
    entry = cache.get(old.key)
    assert entry is not None
    cache.put(entry.model_copy(update={"request": None}))
    report = run(CountingChecker(), store, cache)
    [item] = report.rechecked
    assert item.new_result is not None and is_complete(item.new_result)


def test_same_dependencies_mark_nothing(
    store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    cached(CountingChecker(), store, cache, request())
    assert run(CountingChecker(), store, cache, OLD) == RevalidationReport(marked=(), rechecked=())


def test_mathlib_revision_change_in_lake_manifest_triggers_marking(
    tmp_path: Path, store: FileSystemArtifactStore, cache: VerificationCache
) -> None:
    def manifest(rev: str) -> Path:
        path = tmp_path / f"lake-{rev[0]}.json"
        path.write_text(
            '{"version": "1.1.0", "packages": [{"name": "mathlib", "rev": "' + rev + '"}]}',
            encoding="utf-8",
        )
        return path

    before = dependencies_from_manifest(manifest("a" * 40))
    after = dependencies_from_manifest(manifest("c" * 40))
    old = cached(CountingChecker(), store, cache, request(), before)
    report = run(CountingChecker(), store, cache, after)
    assert report.marked == (old.key,) and len(report.rechecked) == 1
