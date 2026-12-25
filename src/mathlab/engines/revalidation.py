"""Revalidation run after a toolchain or Lake package change (ARCH §18.4; F-04.15).

``revalidate`` is the startup step or command that follows a version change. It takes a
``CachedChecker`` built with the current ``Dependencies`` (normally read from
``lean/lake-manifest.json`` by ``dependencies_from_manifest``) and

1. marks every cache entry checked under other dependencies (``mark_revalidation``), so no
   manual marking is needed,
2. checks each marked entry again with the current version, through the ``CachedChecker``, so the
   new result is archived and cached under its new key,
3. records the new key in the old entry (``superseded_by``) and reports per entry whether the
   verdict changed.

The old entry, its ``VerificationResult`` and its archive stay untouched apart from that
reference: nothing is deleted, a revalidation adds a new check (no history mutation). The old
entry stays marked and is never served again.

A recheck that times out or fails to elaborate is reported as ``failed`` and the entry stays due,
so the next run tries again. ``EngineUnavailableError`` is not caught: without a checker nothing
is decided, and the remaining entries stay due.
"""

from collections.abc import Callable
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.contracts import (
    EngineFailureError,
    EngineTimeoutError,
    RequestContext,
    VerifyRequest,
)
from mathlab.core.entities import VerificationResult
from mathlab.core.epistemic import is_complete
from mathlab.engines.verification_archive import load_manifest
from mathlab.engines.verification_cache import CachedChecker, CacheEntry
from mathlab.storage.artifacts import ArtifactError


class Revalidated(BaseModel):
    """Outcome of rechecking one cache entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    old_key: str
    statement_hash: str
    old_result: VerificationResult
    new_key: str | None
    new_result: VerificationResult | None
    """``None`` if the recheck failed; then ``error`` says why."""
    error: str | None = None

    @property
    def changed(self) -> bool:
        """The verdict (complete check or not) differs between old and new version."""
        return self.new_result is not None and is_complete(self.old_result) != is_complete(
            self.new_result
        )


class RevalidationReport(BaseModel):
    """What a revalidation run marked and rechecked."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    marked: tuple[str, ...]
    """Keys newly marked in this run."""
    rechecked: tuple[Revalidated, ...]

    @property
    def changed(self) -> tuple[Revalidated, ...]:
        return tuple(r for r in self.rechecked if r.changed)

    @property
    def failed(self) -> tuple[Revalidated, ...]:
        return tuple(r for r in self.rechecked if r.new_result is None)


def _request(checker: CachedChecker, entry: CacheEntry) -> VerifyRequest:
    """The request of ``entry``; older entries are rebuilt from the archive manifest."""
    if entry.request is not None:
        return entry.request
    manifest = load_manifest(checker.store, entry.result)
    return VerifyRequest(
        statement_id=manifest.target.id,
        statement_hash=manifest.statement_hash,
        lean_code=manifest.target.lean_code,
        proof_code=manifest.proof_code,
    )


async def revalidate(
    checker: CachedChecker,
    ctx: RequestContext,
    *,
    created_at: AwareDatetime,
    new_id: Callable[[], UUID] = uuid4,
) -> RevalidationReport:
    """Mark entries of other dependency versions and check every due entry again.

    Raises:
        EngineUnavailableError: If the checker cannot run; unchecked entries stay due.
    """
    cache = checker.cache
    marked = tuple(entry.key for entry in cache.mark_revalidation(checker.dependencies))
    rechecked = []
    for entry in cache.revalidation_due():
        try:
            request = _request(checker, entry)
            cached = await checker.check(request, ctx, result_id=new_id(), created_at=created_at)
        except (EngineTimeoutError, EngineFailureError, ArtifactError, ValueError) as error:
            rechecked.append(
                Revalidated(
                    old_key=entry.key,
                    statement_hash=entry.statement_hash,
                    old_result=entry.result,
                    new_key=None,
                    new_result=None,
                    error=str(error) or type(error).__name__,
                )
            )
            continue
        cache.put(entry.model_copy(update={"superseded_by": cached.key}))
        rechecked.append(
            Revalidated(
                old_key=entry.key,
                statement_hash=entry.statement_hash,
                old_result=entry.result,
                new_key=cached.key,
                new_result=cached.result,
            )
        )
    return RevalidationReport(marked=marked, rechecked=tuple(rechecked))


__all__ = ["Revalidated", "RevalidationReport", "revalidate"]
