"""Premise index of the pinned Mathlib (F-10.10, ARCH §11.3).

Every Mathlib theorem of the pinned version is indexed with its name, its type, its module and
the constants its type depends on. A hit carries the exact library reference: Mathlib revision,
Lean toolchain, module and name (ARCH §21, hallucinated lemmas). A name that is not in the index
is not a Mathlib premise of this version.

The index is exported from the Lean image (``export_premises``) and stored as one JSON-lines file:
the first line is the ``MathlibVersion`` it was built from, every further line one ``Premise``.
``load_or_build`` rebuilds it when the pinned version differs from the stored one, so a Mathlib
or toolchain change never serves premises of another version.

The proof agents use it through ``premise_hint`` (premises for a goal, with reference, in the
prompt) and ``unknown_names`` (names of a failed proposal that are no Mathlib theorem of this
version, F-10.24). ``build_in_background`` lets the server start while the export runs.
"""

import json
import logging
import re
import tempfile
import threading
from collections.abc import Callable, Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from mathlab.engines.lean_check import DEFAULT_LIMITS, LEAN_CHECK
from mathlab.engines.sandbox import WORKDIR, SandboxLimits, run_sandboxed
from mathlab.problems.golden import REPO_ROOT

__all__ = [
    "INDEX_NAME",
    "MathlibVersion",
    "Premise",
    "PremiseExportError",
    "PremiseIndex",
    "PremiseSource",
    "build_in_background",
    "export_premises",
    "load_or_build",
    "pinned_version",
    "premise_hint",
    "unknown_names",
]

log = logging.getLogger(__name__)

INDEX_NAME = "mathlib-premises.jsonl"
EXPORT_NAME = "premises.jsonl"
SCRIPT_NAME = "PremiseExport.lean"
EXPORT_LIMITS = DEFAULT_LIMITS.model_copy(update={"timeout_seconds": 3 * 3600})
"""Pretty-printing every Mathlib theorem type takes far longer than one proof check."""

EXPORT_SCRIPT = f"""import Mathlib
open Lean Meta

-- One JSON line per Mathlib theorem: name, module, pretty-printed type, constants of the type.
#eval show MetaM Unit from do
  let env ← getEnv
  let out ← IO.FS.Handle.mk "{WORKDIR}/{EXPORT_NAME}" .write
  for (name, info) in env.constants.map₁.toList do
    let .thmInfo t := info | continue
    if name.isInternalDetail then continue
    let some idx := env.getModuleIdxFor? name | continue
    let mod := env.header.moduleNames[idx.toNat]!
    unless (`Mathlib).isPrefixOf mod do continue
    let type ← ppExpr t.type
    let deps := t.type.getUsedConstants.toList.map (fun c => Json.str c.toString)
    let line := Json.mkObj [
      ("name", Json.str name.toString),
      ("module", Json.str mod.toString),
      ("type", Json.str (toString type)),
      ("dependencies", Json.arr deps.toArray)]
    out.putStrLn line.compress
  out.flush
"""
"""Lean program that writes the export; ``lean-check`` runs it with Mathlib on the path."""

_IDENT = re.compile(r"[A-Za-z_][\w.']*")
NOTATION = {
    "+": "HAdd.hAdd",
    "-": "HSub.hSub",
    "*": "HMul.hMul",
    "/": "HDiv.hDiv",
    "^": "HPow.hPow",
    "%": "HMod.hMod",
    "=": "Eq",
    "≠": "Ne",
    "≤": "LE.le",
    "<": "LT.lt",
    "≥": "GE.ge",
    ">": "GT.gt",
    "\u2223": "Dvd.dvd",
    "∑": "Finset.sum",
    "∏": "Finset.prod",
    "∈": "Membership.mem",
    "¬": "Not",
    "∧": "And",
    "\u2228": "Or",
    "↔": "Iff",
}
"""Constants behind the common notations, so a pretty-printed goal matches what types use."""


class PremiseExportError(RuntimeError):
    """The Lean image could not export the premises."""


class MathlibVersion(BaseModel):
    """The pinned Mathlib revision and Lean toolchain an index belongs to."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mathlib_rev: str = Field(min_length=1)
    toolchain: str = Field(min_length=1)


class Premise(BaseModel):
    """One Mathlib theorem of the pinned version."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    module: str = Field(min_length=1)
    type: str
    dependencies: tuple[str, ...] = ()
    """Constants the statement's type uses."""
    version: MathlibVersion

    @property
    def reference(self) -> str:
        """Exact library reference: ``Mathlib@<rev>/<module>:<name>``."""
        return f"Mathlib@{self.version.mathlib_rev}/{self.module}:{self.name}"


def pinned_version(project: Path = REPO_ROOT / "lean") -> MathlibVersion:
    """Mathlib revision from ``lake-manifest.json`` and toolchain from ``lean-toolchain``.

    Raises:
        ValueError: If the manifest names no ``mathlib`` package.
    """
    manifest = json.loads((project / "lake-manifest.json").read_text("utf-8"))
    rev = next((p["rev"] for p in manifest["packages"] if p.get("name") == "mathlib"), None)
    if rev is None:
        raise ValueError(f"{project / 'lake-manifest.json'} names no mathlib package")
    toolchain = (project / "lean-toolchain").read_text("utf-8").strip()
    return MathlibVersion(mathlib_rev=rev, toolchain=toolchain)


class PremiseIndex:
    """The premises of one Mathlib version, searchable by name and by the constants they use."""

    def __init__(self, version: MathlibVersion, premises: Iterable[Premise]) -> None:
        self.version = version
        self._premises: dict[str, Premise] = {}
        self._by_constant: dict[str, set[str]] = {}
        self._namespaces: frozenset[str] | None = None
        for premise in premises:
            if premise.version != version:
                raise ValueError(f"{premise.name} belongs to another version than the index")
            self._premises[premise.name] = premise
            for constant in premise.dependencies:
                self._by_constant.setdefault(constant, set()).add(premise.name)

    def __len__(self) -> int:
        return len(self._premises)

    def namespaces(self) -> frozenset[str]:
        """Every namespace prefix of an indexed name, e.g. ``Finset`` and ``Nat.Prime``."""
        if self._namespaces is None:
            self._namespaces = frozenset(
                name.rsplit(".", i)[0]
                for name in self._premises
                for i in range(1, name.count(".") + 1)
            )
        return self._namespaces

    def get(self, name: str) -> Premise | None:
        """The premise ``name``; ``None`` if this Mathlib version has no such theorem."""
        return self._premises.get(name)

    def search(self, text: str, k: int = 10) -> list[Premise]:
        """Up to ``k`` premises for a goal or query ``text``, best first.

        A premise scores one point per identifier or notation (``NOTATION``) of ``text`` its type
        uses and one per
        identifier that is a component of its name. Ties keep the shorter, then alphabetically
        first name, so the order is deterministic.
        """
        if k < 1:
            return []
        tokens = set(_IDENT.findall(text))
        tokens.update(constant for symbol, constant in NOTATION.items() if symbol in text)
        scores: dict[str, int] = {}
        for token in tokens:
            for name in self._by_constant.get(token, ()):
                scores[name] = scores.get(name, 0) + 1
        parts = {t.rsplit(".", 1)[-1] for t in tokens}
        for name in self._premises:
            hits = len(parts.intersection(name.split(".")))
            if hits:
                scores[name] = scores.get(name, 0) + hits
        ranked = sorted(scores, key=lambda n: (-scores[n], len(n), n))
        return [self._premises[name] for name in ranked[:k]]

    def write(self, path: Path) -> None:
        """Store the index at ``path``, replacing a previous file only once it is complete."""
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(path.suffix + ".partial")
        with partial.open("w", encoding="utf-8", newline="\n") as out:
            out.write(self.version.model_dump_json() + "\n")
            for premise in self._premises.values():
                out.write(premise.model_dump_json(exclude={"version"}) + "\n")
        partial.replace(path)

    @classmethod
    def read(cls, path: Path) -> "PremiseIndex":
        """The index stored at ``path``.

        Raises:
            ValueError: If the file is empty or a line is not a valid version or premise.
        """
        with path.open(encoding="utf-8") as lines:
            header = next(lines, None)
            if header is None:
                raise ValueError(f"{path} is empty")
            version = MathlibVersion.model_validate_json(header)
            premises = [
                Premise.model_validate({**json.loads(line), "version": version})
                for line in lines
                if line.strip()
            ]
        return cls(version, premises)


def load_or_build(
    directory: Path,
    version: MathlibVersion,
    build: Callable[[MathlibVersion], Iterable[Premise]],
) -> PremiseIndex:
    """The index of ``version`` in ``directory``; built with ``build`` if missing or outdated.

    A stored index of another Mathlib revision or toolchain, or one that cannot be read, is
    rebuilt and replaced.
    """
    path = directory / INDEX_NAME
    if path.exists():
        try:
            stored = PremiseIndex.read(path)
        except (ValueError, OSError) as error:
            log.warning("premise index %s unreadable, rebuilding: %s", path, error)
        else:
            if stored.version == version:
                return stored
            log.info(
                "premise index %s is for %s, rebuilding for %s",
                path,
                stored.version.mathlib_rev,
                version.mathlib_rev,
            )
    index = PremiseIndex(version, build(version))
    index.write(path)
    return index


def export_premises(
    image: str, version: MathlibVersion, limits: SandboxLimits = EXPORT_LIMITS
) -> list[Premise]:
    """Export every Mathlib theorem from the Lean ``image``, which must pin ``version``.

    Raises:
        PremiseExportError: If Lean fails, times out or writes no export.
    """
    with tempfile.TemporaryDirectory(prefix="mathlab-premises-") as tmp:
        work = Path(tmp)
        (work / SCRIPT_NAME).write_text(EXPORT_SCRIPT, encoding="utf-8")
        result = run_sandboxed(image, [LEAN_CHECK, f"{WORKDIR}/{SCRIPT_NAME}"], work, limits)
        export = work / EXPORT_NAME
        if result.exit_code != 0 or not export.exists():
            detail = (result.stdout + result.stderr)[-2000:]
            raise PremiseExportError(f"premise export failed ({result.exit_code}): {detail}")
        with export.open(encoding="utf-8") as lines:
            return [
                Premise.model_validate({**json.loads(line), "version": version})
                for line in lines
                if line.strip()
            ]


PremiseSource = Callable[[], "PremiseIndex | None"]
"""The premise index once available; ``None`` while it is still being built or failed."""

_QUALIFIED = re.compile(r"(?<![\w.'])(?:[A-Z][\w']*\.)+[A-Za-z_][\w']*")


def premise_hint(premises: Iterable[Premise]) -> str:
    """Prompt text listing ``premises`` with their exact references; empty without any."""
    lines = [f"- {p.name} : {p.type}\n  ({p.reference})" for p in premises]
    if not lines:
        return ""
    return (
        "\n\nMathlib theorems of the pinned version that may help, with their references:\n"
        + "\n".join(lines)
        + "\nUse only theorems that exist in this Mathlib version.\n"
    )


def unknown_names(proof: str, index: PremiseIndex) -> tuple[str, ...]:
    """Qualified theorem names in ``proof`` that are not in ``index``, in order of appearance.

    Only names of a namespace the index knows count (``Nat.foo``, ``Finset.bar``), so tactic
    keywords and local names are left out. The index holds the Mathlib theorems only: a name of
    the Lean core is reported too, as not being a Mathlib theorem of this version.
    """
    namespaces = index.namespaces()
    found: list[str] = []
    for name in _QUALIFIED.findall(proof):
        if name in found or index.get(name) is not None:
            continue
        if name.rsplit(".", 1)[0] in namespaces:
            found.append(name)
    return tuple(found)


def build_in_background(
    directory: Path,
    version: MathlibVersion,
    build: Callable[[MathlibVersion], Iterable[Premise]],
) -> PremiseSource:
    """Start ``load_or_build`` in a daemon thread; the result answers ``None`` until it is done.

    A failed build is logged and leaves the source at ``None``, so runs start without premises.
    """
    ready: list[PremiseIndex] = []

    def work() -> None:
        try:
            ready.append(load_or_build(directory, version, build))
        except Exception:
            log.exception("premise index unavailable, runs start without Mathlib premises")
        else:
            log.info("premise index ready: %d Mathlib theorems", len(ready[0]))

    threading.Thread(target=work, name="premise-index", daemon=True).start()
    return lambda: ready[0] if ready else None
