"""Registry of proof method definitions (ARCH §5.2, §4.1; F-06.02).

The registry holds every version of every method it was given. A method version is identified
by ``(id, version)`` and gets a stable ``proof_method_id``, a UUIDv5 of both, which a
``ProofAttempt`` stores (``ProofAttempt.proof_method_id``). Registering a newer version never
replaces an older one, so an attempt keeps resolving to the definition it ran with.

A version is immutable: registering the same ``(id, version)`` again with different content is
rejected, so a changed method must carry a new version. Registering identical content again is
a no-op, which makes reloading a catalogue directory idempotent.

Queries (by category, applicability or precondition) look at the latest version of each method
and return it ordered by ``id``, so their result does not depend on load order. Versions compare
numerically per component: ``1.10`` is newer than ``1.9``.
"""

from pathlib import Path
from uuid import UUID, uuid5

from mathlab.methods.schema import MethodDefinition, load_method

CATALOGUE = Path(__file__).parent
"""Directory of the method definitions shipped with MathLab."""

METHOD_NAMESPACE = UUID("6f0c8f9e-5b7a-4d0e-9a51-2f4c1d6b8e30")
"""Namespace of ``proof_method_id``; fixed so ids stay stable across processes."""


def proof_method_id(method_id: str, version: str) -> UUID:
    """The stable id of one method version, as stored in ``ProofAttempt.proof_method_id``."""
    return uuid5(METHOD_NAMESPACE, f"{method_id}@{version}")


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


class MethodRegistry:
    """In-memory catalogue of method versions."""

    def __init__(self) -> None:
        self._versions: dict[str, dict[str, MethodDefinition]] = {}

    def register(self, method: MethodDefinition) -> UUID:
        """Add one method version and return its ``proof_method_id``.

        Raises:
            ValueError: The version is already registered with different content.
        """
        versions = self._versions.setdefault(method.id, {})
        known = versions.get(method.version)
        if known is not None and known != method:
            raise ValueError(
                f"{method.id} version {method.version} is already registered with different "
                "content; a changed method needs a new version"
            )
        versions[method.version] = method
        return proof_method_id(method.id, method.version)

    def load_directory(self, directory: Path) -> tuple[UUID, ...]:
        """Register every ``*.yaml`` file in ``directory``, in file name order."""
        return tuple(self.register(load_method(path)) for path in sorted(directory.glob("*.yaml")))

    def get(self, method_id: str, version: str | None = None) -> MethodDefinition:
        """One version of a method, the latest without ``version``.

        Raises:
            KeyError: The method or version is unknown.
        """
        versions = self._versions.get(method_id)
        if not versions:
            raise KeyError(f"unknown method {method_id}")
        if version is None:
            return versions[max(versions, key=_version_key)]
        if version not in versions:
            raise KeyError(f"unknown version {version} of method {method_id}")
        return versions[version]

    def resolve(self, method_ref: UUID) -> MethodDefinition:
        """The method version an attempt's ``proof_method_id`` refers to.

        Raises:
            KeyError: No registered version has this id.
        """
        for method_id, versions in self._versions.items():
            for version, method in versions.items():
                if proof_method_id(method_id, version) == method_ref:
                    return method
        raise KeyError(f"unknown proof method id {method_ref}")

    def versions(self, method_id: str) -> tuple[str, ...]:
        """All registered versions of a method, oldest first."""
        return tuple(sorted(self._versions.get(method_id, {}), key=_version_key))

    def latest(self) -> tuple[MethodDefinition, ...]:
        """The latest version of every method, ordered by id."""
        return tuple(self.get(method_id) for method_id in sorted(self._versions))

    def by_category(self, category: str) -> tuple[MethodDefinition, ...]:
        return tuple(m for m in self.latest() if m.category == category)

    def applicable_to(self, tag: str) -> tuple[MethodDefinition, ...]:
        return tuple(m for m in self.latest() if tag in m.applicable_to)

    def requiring(self, precondition: str) -> tuple[MethodDefinition, ...]:
        return tuple(m for m in self.latest() if precondition in m.preconditions)


__all__ = ["CATALOGUE", "METHOD_NAMESPACE", "MethodRegistry", "proof_method_id"]
