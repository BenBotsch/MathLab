"""Theorems a checked proof uses, read from its proof term (ARCH §11.2; F-10.26).

The text of a proof does not say which theorems it uses: a name can stand in a comment, and a
tactic adds lemmas nobody wrote. The proof term Lean built does. ``used_theorems`` compiles the
archived source of a check to an ``.olean`` and lists the theorems of imported modules that the
value of the checked theorem refers to, directly or through declarations of the source itself.

The source contains the untrusted proof, so the module is read as ``mathlab.engines.lean_module``
checks it: apart from the run that wrote it, and only if it proves exactly the checked statement.
A source that sets out to mislead can still put another such proof in place of the one that was
checked.

This reads what was checked. It verifies nothing and changes no status.
"""

import json
from collections.abc import Collection

from pydantic import BaseModel, ConfigDict

from mathlab.engines.lean_check import DEFAULT_LIMITS
from mathlab.engines.lean_module import check_module
from mathlab.engines.sandbox import SandboxLimits


class UsedTheorem(BaseModel):
    """One theorem of an imported module."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    module: str


class UsedTheoremsError(RuntimeError):
    """The theorems a proof uses could not be read."""


def used_theorems(
    image: str,
    source: str,
    statement: str,
    theorem: str,
    axioms: Collection[str],
    limits: SandboxLimits = DEFAULT_LIMITS,
) -> tuple[UsedTheorem, ...]:
    """The imported theorems the proof of ``theorem`` in ``source`` uses, sorted by name.

    Args:
        image: The Lean image; it has to be the one the source was checked with.
        source: The complete checked file, as archived.
        statement: The statement of ``theorem`` without proof (``lean_check.statement_source``).
        theorem: The name of the checked theorem, without ``_root_``.
        axioms: The axioms the check permitted.

    Raises:
        UsedTheoremsError: If a file does not compile, the module does not prove the statement
            or a sandbox exceeds its limits.
        FileNotFoundError: If the sandbox cannot be started.
    """
    run = check_module(image, source, statement, theorem, axioms, limits, mode="used")
    if not run.passed:
        detail = (run.stdout + run.stderr)[-2000:]
        raise UsedTheoremsError(f"lean could not read the module: {detail}")
    found = (UsedTheorem.model_validate(json.loads(line)) for line in run.stdout.splitlines())
    return tuple(sorted(found, key=lambda used: used.name))


__all__ = ["UsedTheorem", "UsedTheoremsError", "used_theorems"]
