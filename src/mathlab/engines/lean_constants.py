"""Theorems a checked proof uses, read from its proof term (ARCH §11.2; F-10.26).

The text of a proof does not say which theorems it uses: a name can stand in a comment, and a
tactic adds lemmas nobody wrote. The proof term Lean built does. ``used_theorems`` compiles the
archived source of a check to an ``.olean`` and lists the theorems of imported modules that the
value of the checked theorem refers to, directly or through declarations of the source itself.

The source contains the untrusted proof, which can run code while it is elaborated and so can
write another module than the one Lean would. Nothing from that run is trusted:

* The module is compiled in one sandbox and the statement without any proof in another one.
* A third sandbox holds only the two modules and the reading script. ``leanchecker`` replays
  the module through the kernel, the type of the theorem and every declaration of the module it
  mentions have to equal those of the statement, and only the axioms of the policy are accepted.
  Importing a module does not run code of it.

So each name stems from a kernel-checked proof of exactly the checked statement. A source that
sets out to mislead can still put another such proof in place of the one that was checked.

This reads what was checked. It verifies nothing and changes no status.
"""

import json
import tempfile
from collections.abc import Collection
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from mathlab.engines.lean_check import (
    DEFAULT_LIMITS,
    LEAN_CHECK,
    MODULE_NAME,
)
from mathlab.engines.sandbox import WORKDIR, SandboxLimits, SandboxResult, run_sandboxed

STATEMENT_MODULE = "Statement"
OLEAN_NAME = f"{MODULE_NAME}.olean"
STATEMENT_OLEAN = f"{STATEMENT_MODULE}.olean"
SCRIPT_NAME = "UsedTheorems.lean"

# Arguments: the theorem, then the permitted axioms. One JSON line per theorem of an imported
# module.
SCRIPT = f"""import Lean
open Lean

def fail (message : String) : IO Unit := throw <| IO.userError message

def load (module : Name) : IO Environment := importModules #[{{ module }}] {{}}

def isLocal (env : Environment) (module : Name) (name : Name) : Bool :=
  match env.getModuleIdxFor? name with
  | some idx => env.header.moduleNames[idx.toNat]! == module
  | none => false

/-- The theorem as its statement reads: its type and every declaration of the module the type
mentions, written out. Two modules state the same if these texts are equal. -/
partial def describe (env : Environment) (module : Name) (root : Name) : IO String := do
  let mut todo := #[root]
  let mut seen : NameSet := {{}}
  let mut text := ""
  while !todo.isEmpty do
    let name := todo.back!
    todo := todo.pop
    if seen.contains name then continue
    seen := seen.insert name
    unless isLocal env module name do
      text := text ++ s!"imported {{name}};"
      continue
    let some info := env.find? name | continue
    let value := if name == root then none else info.value? (allowOpaque := true)
    text := text ++ s!"{{name}} {{info.levelParams}} {{reprStr info.type}} {{reprStr value}};"
    todo := todo ++ info.type.getUsedConstants
    if let some found := value then todo := todo ++ found.getUsedConstants
  return text

def main (args : List String) : IO Unit := do
  -- Not findSysroot: it starts `lean` again, which the sandbox user cannot do through elan.
  let bin ← IO.appDir
  let some sysroot := bin.parent | fail "lean has no sysroot"
  initSearchPath sysroot
  searchPathRef.modify (System.FilePath.mk "{WORKDIR}" :: ·)
  if let ["statement", theorem_] := args then
    let env ← load `{STATEMENT_MODULE}
    IO.print (← describe env `{STATEMENT_MODULE} theorem_.toName)
    return
  let theorem_ :: allowed := args | fail "expected the name of a theorem"
  let path := System.SearchPath.toString (← searchPathRef.get)
  -- Each child loads the imports on its own; one process cannot hold Mathlib twice.
  let child (program : String) (arguments : Array String) : IO String := do
    let out ← IO.Process.output {{
      cmd := (bin / program).toString, args := arguments,
      env := #[("LEAN_PATH", some path), ("LEAN_SYSROOT", some sysroot.toString)] }}
    unless out.exitCode == 0 do
      throw <| IO.userError s!"{{program}} rejects the module: {{out.stderr}}{{out.stdout}}"
    return out.stdout
  discard <| child "leanchecker" #["{MODULE_NAME}"]
  let stated ← child "lean" #["--run", "{WORKDIR}/{SCRIPT_NAME}", "statement", theorem_]
  let env ← load `{MODULE_NAME}
  if env.header.moduleNames.contains `{STATEMENT_MODULE} then fail "the module imports Statement"
  let root := theorem_.toName
  unless isLocal env `{MODULE_NAME} root && (env.find? root matches some (.thmInfo _)) do
    fail s!"unknown theorem {{theorem_}}"
  unless (← describe env `{MODULE_NAME} root) == stated do
    fail s!"{{theorem_}} differs from the statement"
  let mut todo := #[root]
  let mut seen : NameSet := {{}}
  while !todo.isEmpty do
    let name := todo.back!
    todo := todo.pop
    if seen.contains name then continue
    seen := seen.insert name
    let some info := env.find? name | continue
    let some idx := env.getModuleIdxFor? name | continue
    let mod := env.header.moduleNames[idx.toNat]!
    if info matches .axiomInfo _ then
      unless allowed.contains name.toString do fail s!"the proof uses the axiom {{name}}"
    if mod == `{MODULE_NAME} then
      todo := todo ++ info.type.getUsedConstants
      if let some value := info.value? (allowOpaque := true) then
        todo := todo ++ value.getUsedConstants
    else if info matches .thmInfo _ then
      unless name.isInternalDetail do
        IO.println (Json.mkObj
          [("name", Json.str name.toString), ("module", Json.str mod.toString)]).compress
"""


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
    module = _compile(image, MODULE_NAME, source, limits)
    stated = _compile(image, STATEMENT_MODULE, statement, limits)
    with tempfile.TemporaryDirectory(prefix="mathlab-constants-") as reading:
        work = Path(reading)
        (work / OLEAN_NAME).write_bytes(module)
        (work / STATEMENT_OLEAN).write_bytes(stated)
        (work / SCRIPT_NAME).write_text(SCRIPT, encoding="utf-8")
        script = f"{WORKDIR}/{SCRIPT_NAME}"
        command = [LEAN_CHECK, "--run", script, theorem, *sorted(axioms)]
        result = run_sandboxed(image, command, work, limits)
        _require(result, "read the module")
    found = (UsedTheorem.model_validate(json.loads(line)) for line in result.stdout.splitlines())
    return tuple(sorted(found, key=lambda used: used.name))


def _compile(image: str, module: str, source: str, limits: SandboxLimits) -> bytes:
    """The ``.olean`` of ``source``, compiled in a sandbox of its own."""
    with tempfile.TemporaryDirectory(prefix="mathlab-olean-") as compiled:
        work = Path(compiled)
        (work / f"{module}.lean").write_text(source, encoding="utf-8")
        output = f"{WORKDIR}/{module}.olean"
        command = [LEAN_CHECK, "-o", output, f"{WORKDIR}/{module}.lean"]
        _require(run_sandboxed(image, command, work, limits), f"compile {module}")
        olean = work / f"{module}.olean"
        # The untrusted run wrote the directory: a link must not be followed on the host.
        if olean.is_symlink() or not olean.is_file():
            raise UsedTheoremsError("lean wrote no module")
        return olean.read_bytes()


def _require(result: SandboxResult, step: str) -> None:
    if result.exit_code != 0 or result.timed_out:
        detail = (result.stdout + result.stderr)[-2000:]
        raise UsedTheoremsError(f"lean could not {step}: {detail}")


__all__ = ["UsedTheorem", "UsedTheoremsError", "used_theorems"]
