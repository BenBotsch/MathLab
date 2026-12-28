"""Checking a compiled proof module apart from the run that wrote it (F-04.25, F-10.26).

A proof is untrusted text that can run code while Lean elaborates it. It can write another
``.olean`` than the one Lean would, print whatever it likes and end the process with exit code 0.
So nothing such a run says is a verdict, and only its module file is carried on:

1. The module is compiled in one sandbox and the statement without any proof in another one,
   both under the same module name because names Lean makes up contain it.
2. A third sandbox holds only the two modules and the checking script, so no code of the proof
   runs there; importing a module does not run code of it.
3. There the module has to be built as Lean builds one, so that the kernel checks what is
   compared here. The type of the theorem, every declaration of the module it mentions and the
   imports of the module have to equal those of the statement, every axiom the theorem depends on
   has to be permitted, and ``leanchecker`` or ``nanoda`` has to accept the proof.

A passed check therefore means that a proof of exactly the statement exists. It does not mean
that the submitted text is that proof. The sandbox reads an ``.olean`` the proof may have written
byte by byte, and Lean does not validate that format; a file crafted to corrupt the reader is not
covered.
"""

import tempfile
from collections.abc import Collection, Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from mathlab.core.failures import FailureClass
from mathlab.engines.sandbox import WORKDIR, SandboxLimits, SandboxResult, run_sandboxed

LEAN_CHECK = "/home/lean/bin/lean-check"
MODULE_NAME = "Proof"
OLEAN_NAME = f"{MODULE_NAME}.olean"
STATEMENT_DIR = "statement"
SCRIPT_NAME = "CheckModule.lean"
NANODA_CONFIG = "nanoda.json"

# Arguments: a mode (check, check-fresh, nanoda or used), the theorem, then the permitted axioms.
SCRIPT = f"""import Lean
open Lean

def fail {{a : Type}} (message : String) : IO a := throw <| IO.userError message

def load (module : Name) : IO Environment := importModules #[{{ module }}] {{}}

def isLocal (env : Environment) (module : Name) (name : Name) : Bool :=
  match env.getModuleIdxFor? name with
  | some idx => env.header.moduleNames[idx.toNat]! == module
  | none => false

/-- An expression without binder names and metadata, which do not change its meaning. Names
Lean makes up carry the module name, so they differ between the two modules. -/
partial def anonymize : Expr → Expr
  | .forallE _ type body info => .forallE .anonymous (anonymize type) (anonymize body) info
  | .lam _ type body info => .lam .anonymous (anonymize type) (anonymize body) info
  | .letE _ type value body nonDep =>
      .letE .anonymous (anonymize type) (anonymize value) (anonymize body) nonDep
  | .app function argument => .app (anonymize function) (anonymize argument)
  | .mdata _ inner => anonymize inner
  | .proj struct index inner => .proj struct index (anonymize inner)
  | other => other

/-- `leanchecker` and `importModules` agree on a module only if it is as Lean writes one. Each
of them reads another one of two entries with the same name, `importModules` lets a theorem of
the module replace an imported axiom, and the kernel adds the types an inductive type lists as
its block without looking at what they are. -/
def requireWellFormed (env : Environment) (module : Name) : IO Unit := do
  let some own := env.header.moduleNames.idxOf? module | fail s!"{{module}} is missing"
  let data := env.header.moduleData[own]!
  unless data.constNames.size == data.constants.size do fail "malformed module: names"
  let mut declared : Std.HashMap Name ConstantInfo := {{}}
  for name in data.constNames, info in data.constants do
    unless name == info.name && !declared.contains name do
      fail s!"malformed module: {{name}} is not declared exactly once"
    declared := declared.insert name info
  for info in data.constants do
    let name := info.name
    if let some idx := env.getModuleIdxFor? name then
      if idx.toNat != own then
        let imported := env.header.moduleData[idx.toNat]!
        if let some found := imported.constNames.idxOf? name then
          unless info matches .thmInfo _ && imported.constants[found]! matches .thmInfo _ do
            fail s!"malformed module: {{name}} replaces an imported declaration"
    match info with
    | .inductInfo type =>
      let inBlock (other : Name) : Bool :=
        match declared[other]? with
        | some (.inductInfo found) => found.all == type.all
        | _ => false
      let isCtor (ctor : Name) : Bool :=
        match declared[ctor]? with
        | some (.ctorInfo found) => found.induct == name
        | _ => false
      unless type.all.contains name && type.all.all inBlock && type.ctors.all isCtor do
        fail s!"malformed module: inductive type {{name}}"
    | .quotInfo _ => fail s!"malformed module: {{name}} declares a quotient"
    | _ => pure ()

/-- What a declaration is, apart from its type and value. -/
def kind : ConstantInfo → String
  | .axiomInfo info => s!"axiom {{info.isUnsafe}}"
  | .defnInfo info => s!"def {{reprStr info.safety}}"
  | .thmInfo _ => "theorem"
  | .opaqueInfo info => s!"opaque {{info.isUnsafe}}"
  | .quotInfo _ => "quotient"
  | .inductInfo info =>
      let sizes := s!"{{info.numParams}} {{info.numIndices}}"
      s!"inductive {{info.isUnsafe}} {{sizes}} {{info.all}} {{info.ctors}}"
  | .ctorInfo info =>
      let place := s!"{{info.induct}} {{info.cidx}} {{info.numParams}} {{info.numFields}}"
      s!"constructor {{info.isUnsafe}} {{place}}"
  | .recInfo info => s!"recursor {{info.isUnsafe}}"

/-- The declarations that belong to one without appearing in its type or value. -/
def members : ConstantInfo → List Name
  | .inductInfo info => info.all ++ info.ctors
  | .ctorInfo info => [info.induct]
  | .recInfo info => info.all
  | _ => []

/-- The theorem as its statement reads: its type and every declaration of the module the type
mentions, written out. Two modules state the same if these texts are equal. -/
partial def describe (env : Environment) (module : Name) (root : Name) : IO String := do
  let mut todo := #[root]
  let mut seen : NameSet := {{}}
  let some root_module := env.header.moduleNames.idxOf? module | fail s!"{{module}} is missing"
  let imports := env.header.moduleData[root_module]!.imports.map (·.module)
  let mut text := s!"imports {{imports}};"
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
    let shown := (anonymize info.type, value.map anonymize)
    text := text ++ s!"{{kind info}} {{name}} {{info.levelParams}} {{reprStr shown}};"
    todo := todo ++ (members info).toArray ++ info.type.getUsedConstants
    if let some found := value then todo := todo ++ found.getUsedConstants
  return text

/-- Every axiom `root` depends on has to be permitted, through imported declarations too. -/
def requireAxioms (env : Environment) (root : Name) (allowed : List String) : IO Unit := do
  let mut todo := #[root]
  let mut seen : NameSet := {{}}
  while !todo.isEmpty do
    let name := todo.back!
    todo := todo.pop
    if seen.contains name then continue
    seen := seen.insert name
    let some info := env.find? name | fail s!"unknown constant {{name}}"
    if info matches .axiomInfo _ then
      unless allowed.contains name.toString do fail s!"the proof uses the axiom {{name}}"
    todo := todo ++ info.type.getUsedConstants
    if let some value := info.value? (allowOpaque := true) then
      todo := todo ++ value.getUsedConstants
    if let .inductInfo inductive_ := info then
      todo := todo ++ inductive_.ctors.toArray

/-- The theorems of imported modules that the declarations of the proof module refer to. -/
def listUsed (env : Environment) (root : Name) : IO Unit := do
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
    if mod == `{MODULE_NAME} then
      todo := todo ++ info.type.getUsedConstants
      if let some value := info.value? (allowOpaque := true) then
        todo := todo ++ value.getUsedConstants
    else if info matches .thmInfo _ then
      unless name.isInternalDetail do
        IO.println (Json.mkObj
          [("name", Json.str name.toString), ("module", Json.str mod.toString)]).compress

def main (args : List String) : IO Unit := do
  -- Not findSysroot: it starts `lean` again, which the sandbox user cannot do through elan.
  let bin ← IO.appDir
  let some sysroot := bin.parent | fail "lean has no sysroot"
  initSearchPath sysroot
  if let ["statement", theorem_] := args then
    searchPathRef.modify (System.FilePath.mk "{WORKDIR}/{STATEMENT_DIR}" :: ·)
    let env ← load `{MODULE_NAME}
    IO.print (← describe env `{MODULE_NAME} theorem_.toName)
    return
  searchPathRef.modify (System.FilePath.mk "{WORKDIR}" :: ·)
  let mode :: theorem_ :: allowed := args | fail "expected a mode and the name of a theorem"
  let path := System.SearchPath.toString (← searchPathRef.get)
  -- Each child loads the imports on its own; one process cannot hold Mathlib twice.
  let child (program : String) (arguments : Array String) (input : Option String := none) :
      IO String := do
    let out ← IO.Process.output (input? := input) {{
      cmd := (bin / program).toString, args := arguments,
      env := #[("LEAN_PATH", some path), ("LEAN_SYSROOT", some sysroot.toString)] }}
    unless out.exitCode == 0 do
      throw <| IO.userError s!"{{program}} rejects the module: {{out.stderr}}{{out.stdout}}"
    return out.stdout
  if mode == "check" || mode == "used" then
    discard <| child "leanchecker" #["{MODULE_NAME}"]
  else if mode == "check-fresh" then
    discard <| child "leanchecker" #["--fresh", "{MODULE_NAME}"]
  else unless mode == "nanoda" do fail s!"unknown mode {{mode}}"
  let stated ← child "lean" #["--run", "{WORKDIR}/{SCRIPT_NAME}", "statement", theorem_]
  let env ← load `{MODULE_NAME}
  requireWellFormed env `{MODULE_NAME}
  let root := theorem_.toName
  unless isLocal env `{MODULE_NAME} root && (env.find? root matches some (.thmInfo _)) do
    fail s!"unknown theorem {{theorem_}}"
  unless (← describe env `{MODULE_NAME} root) == stated do
    fail s!"{{theorem_}} differs from the statement"
  requireAxioms env root allowed
  if mode == "used" then listUsed env root
  if mode == "nanoda" then
    let exported ← child "leanexport" #["{MODULE_NAME}", "--", theorem_]
    IO.print (← child "nanoda_bin" #["{WORKDIR}/{NANODA_CONFIG}"] (some exported))
"""


class ModuleCheck(BaseModel):
    """The run that decided about a module, or the compile run that gave none."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    passed: bool
    exit_code: int | None
    timed_out: bool
    stdout: str
    stderr: str
    cpu_seconds: float | None = None
    """CPU time of all sandbox runs; ``None`` if one was not measured."""


def check_module(
    image: str,
    source: str,
    statement: str,
    theorem: str,
    axioms: Collection[str],
    limits: SandboxLimits,
    *,
    mode: str,
    files: Mapping[str, str] | None = None,
    measure_cpu: bool = False,
) -> ModuleCheck:
    """Whether the module of ``source`` proves ``theorem`` as ``statement`` states it.

    Args:
        image: The Lean image.
        source: The complete checked file, with the untrusted proof.
        statement: The statement of ``theorem`` without proof (``lean_check.statement_source``).
        theorem: The name of the checked theorem.
        axioms: The permitted axioms.
        limits: Limits of each of the three sandboxes.
        mode: ``check`` or ``check-fresh`` (``leanchecker``), ``nanoda`` or ``used``.
        files: Further files of the checking sandbox, name to content.
        measure_cpu: Whether to measure the CPU time of the runs.

    Raises:
        FileNotFoundError: If the sandbox cannot be started.
    """
    runs: list[SandboxResult] = []
    modules: list[bytes] = []
    for name, text in (("the proof", source), ("the statement", statement)):
        with tempfile.TemporaryDirectory(prefix="mathlab-olean-") as compiled:
            work = Path(compiled)
            (work / f"{MODULE_NAME}.lean").write_text(text, encoding="utf-8")
            target = f"{WORKDIR}/{OLEAN_NAME}"
            command = [LEAN_CHECK, "-o", target, f"{WORKDIR}/{MODULE_NAME}.lean"]
            run = run_sandboxed(image, command, work, limits, measure_cpu=measure_cpu)
            runs.append(run)
            olean = work / OLEAN_NAME
            # The untrusted run wrote the directory: a link must not be followed on the host.
            if not _succeeded(run) or olean.is_symlink() or not olean.is_file():
                return _result(runs, passed=False, note=f"lean wrote no module for {name}")
            modules.append(olean.read_bytes())
    with tempfile.TemporaryDirectory(prefix="mathlab-check-") as checking:
        work = Path(checking)
        (work / OLEAN_NAME).write_bytes(modules[0])
        (work / STATEMENT_DIR).mkdir()
        (work / STATEMENT_DIR / OLEAN_NAME).write_bytes(modules[1])
        (work / SCRIPT_NAME).write_text(SCRIPT, encoding="utf-8")
        for file, content in (files or {}).items():
            (work / file).write_text(content, encoding="utf-8")
        script = f"{WORKDIR}/{SCRIPT_NAME}"
        command = [LEAN_CHECK, "--run", script, mode, theorem.removeprefix("_root_.")]
        command += sorted(axioms)
        runs.append(run_sandboxed(image, command, work, limits, measure_cpu=measure_cpu))
    return _result(runs, passed=_succeeded(runs[-1]))


def _succeeded(run: SandboxResult) -> bool:
    exceeded = run.timed_out or run.failure_class is FailureClass.RESOURCE_EXHAUSTION
    return run.exit_code == 0 and not exceeded


def _result(runs: list[SandboxResult], *, passed: bool, note: str = "") -> ModuleCheck:
    last = runs[-1]
    cpu = [run.cpu_seconds for run in runs]
    return ModuleCheck(
        passed=passed,
        exit_code=last.exit_code,
        timed_out=last.timed_out or last.failure_class is FailureClass.RESOURCE_EXHAUSTION,
        stdout=last.stdout,
        stderr=f"{last.stderr}\n{note}" if note else last.stderr,
        cpu_seconds=None if None in cpu else sum(c for c in cpu if c is not None),
    )
