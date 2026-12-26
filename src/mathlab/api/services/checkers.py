"""Checkers and confirmed targets the run services share."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
from mathlab.engines.verification_cache import CachedChecker, Dependencies, VerificationCache
from mathlab.proofs.lemmas import LemmaTargets
from mathlab.storage.artifacts import ArtifactStore

TargetLookup = Callable[[UUID], ConfirmedStatement | None]


class RunCheckers:
    """The checker of run targets and the one of lemma obligations, with their targets."""

    def __init__(
        self,
        checker: Callable[[TargetLookup], LeanChecker],
        artifacts: ArtifactStore,
        cache: tuple[VerificationCache, Dependencies] | None,
        clock: Callable[[], datetime],
    ) -> None:
        self.targets: dict[UUID, ConfirmedStatement] = {}

        def cached(targets: TargetLookup) -> LeanChecker | CachedChecker:
            plain = checker(targets)
            return plain if cache is None else CachedChecker(plain, artifacts, *cache, clock=clock)

        # Search, lemmas, proposals and the golden suite share one cache (F-04.17, F-04.18).
        self.factory = cached
        self.checker = cached(self.targets.get)
        # Lemma obligations get their own checker that knows only lemma targets (F-08.14).
        self.lemmas = LemmaTargets(TOOLCHAIN)
        self.lemma_checker = cached(self.lemmas.get)
        # A recheck must not be answered from the cache (F-22.09).
        self.uncached = checker(self.targets.get)
        # An extracted lemma gets evidence of its own, not that of an earlier check (F-25.08).
        self.uncached_lemmas = checker(self.lemmas.get)
