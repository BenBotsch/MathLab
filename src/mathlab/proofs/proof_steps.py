# ruff: noqa: RUF001  (Lean notation)

"""Accepted proof steps and concepts of an archived proof (ARCH §14.3 steps 1 and 2; F-13.01).

``extract_steps`` reads a formally accepted proof from the verification archive (F-04.07) and
lets Lean elaborate the archived source once more in the sandbox. This time Lean also writes the
elaborator's record of every tactic: goals before and after, the proof term it built and the names
written in the source. Two things come out of it:

* **Steps**: every tactic in source order, nested tactics after the step that contains them. A
  step names the goals it worked on, the goals it left open, the theorems its part of the proof
  term uses and the hypotheses it uses. Its dependencies are

  - ``opened_by``: the step that opened its goal; ``None`` if it starts the proof,
  - ``introduced_by`` of each used hypothesis: the step it comes from, ``None`` if it belongs to
    the statement,
  - ``proved_by``: the later steps that prove the goals it left open. The step alone is valid
    only together with them.

* **Concepts**: definitions and types the statement uses, and those the theorems named in the
  proof add, with module and docstring of the library. Instances, constructors and numerals are
  left out. Types and classes are ``Concept``, all other definitions ``Definition`` (ARCH §11.1).

``cited`` separates theorems written in the proof from those automation such as ``simp`` or
``ring`` found. A step that contains others lists only the theorems these do not use already.
Alternatives Lean tried and took back are no steps. Containers (``by``, ``·``, ``<;>``,
parentheses) are not steps of their own. A proof without tactics is one step of kind ``term``. In
a proof that wraps tactics in a term, the theorems of that term appear only in
``ProofSteps.premises``, which covers the whole proof.

The extraction explains a proof and proves nothing: it starts only for a complete
``VerificationResult``, returns no verdict and cannot change one. The archived source is untrusted
code and runs under the limits of the original check.
"""

import json
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mathlab.core.entities import VerificationResult
from mathlab.core.epistemic import is_complete
from mathlab.core.lean_context import split_context
from mathlab.engines.lean_check import GOAL_NAME, LEAN_CHECK, SOURCE_NAME, theorem_name
from mathlab.engines.sandbox import WORKDIR, SandboxLimits, run_sandboxed
from mathlab.engines.verification_archive import load_manifest
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.knowledge import ObjectClass

__all__ = [
    "Concept",
    "Goal",
    "Hypothesis",
    "Premise",
    "ProofStep",
    "ProofSteps",
    "StepExtractionError",
    "StepRunner",
    "UsedHypothesis",
    "extract_steps",
    "run_extraction",
]

SCRIPT_NAME = "StepExport.lean"
EXPORT_NAME = "steps.json"
TERM = "term"
THEOREM_KINDS = frozenset({"theorem", "axiom"})
TYPE_KINDS = frozenset({"inductive", "structure", "class"})
CONCEPT_KINDS = TYPE_KINDS | {"definition"}
NUMERALS = frozenset({"OfNat", "OfNat.ofNat"})
"""Constants behind every numeral; they say nothing about the mathematics."""

EXPORT_SCRIPT = r"""
open Lean Meta Elab

namespace MathlabSteps

structure Raw where
  ctx : ContextInfo
  info : TacticInfo
  start : Nat
  stop : Nat

structure Acc where
  steps : Array Raw := #[]
  cited : Array (Nat × Name) := #[]

def containers : List SyntaxNodeKind := [
  ``Parser.Tactic.tacticSeq, ``Parser.Tactic.tacticSeq1Indented,
  ``Parser.Tactic.tacticSeqBracketed, ``Parser.Tactic.paren, ``Parser.Term.byTactic,
  ``cdot, ``Parser.Tactic.«tactic_<;>_», ``Parser.Tactic.first, nullKind]

/-- Byte range of syntax that stands in the source itself, not in a macro expansion. -/
def range? (stx : Syntax) : Option (Nat × Nat) := do
  let .original .. := stx.getHeadInfo | none
  let a ← stx.getPos? true
  let b ← stx.getTailPos? true
  return (a.byteIdx, b.byteIdx)

def isStep (env : Environment) (stx : Syntax) : Bool :=
  !containers.contains stx.getKind &&
    ((Parser.parserExtension.getState env).categories.find? `tactic).any
      (·.kinds.contains stx.getKind)

def solved (ti : TacticInfo) (g : MVarId) : Bool :=
  ti.mctxAfter.eAssignment.contains g || ti.mctxAfter.dAssignment.contains g

partial def collect (ctx? : Option ContextInfo) (t : InfoTree) : StateM Acc Unit := do
  match t with
  | .context i t => collect (i.mergeIntoOuter? ctx?) t
  | .hole _ => return
  | .node info ts =>
    if let some ctx := ctx? then
      match info with
      | .ofTacticInfo ti =>
        if let some (a, b) := range? ti.stx then
          -- A run that assigned none of its goals failed or changed nothing.
          if isStep ctx.env ti.stx && ti.goalsBefore.any (solved ti) then
            modify fun s => { s with steps := s.steps.push ⟨ctx, ti, a, b⟩ }
      | .ofTermInfo ti =>
        if let some (a, _) := range? ti.stx then
          if ti.stx.isIdent && !ti.isBinder then
            if let .const n _ := ti.expr.getAppFn then
              modify fun s => { s with cited := s.cited.push (a, n) }
      | _ => pure ()
    for t in ts do collect ctx? t

def pp (e : Expr) : MetaM String := return (← ppExpr e).pretty 100000

def goalJson (g : MVarId) : MetaM Json := g.withContext do
  let mut hyps := #[]
  for d in ← getLCtx do
    if d.isImplementationDetail then continue
    hyps := hyps.push <| Json.mkObj [
      ("id", toString d.fvarId.name), ("name", toString d.userName.eraseMacroScopes),
      ("type", ← pp (← instantiateMVars d.type))]
  return Json.mkObj [
    ("id", toString g.name), ("target", ← pp (← instantiateMVars (← g.getType))),
    ("hypotheses", Json.arr hyps)]

def isLocal (env : Environment) (n : Name) : Bool := (env.getModuleIdxFor? n).isNone

structure Used where
  constants : NameSet := {}
  fvars : NameSet := {}
  opened : NameSet := {}

/-- Constants, hypotheses and open goals of a proof term. Stops at the goals in `stop`, which
other steps prove. Looks through constants of the file for which `inside` holds. -/
partial def used (env : Environment) (mctx : MetavarContext) (stop : NameSet)
    (inside : Name → Bool) (root : Expr) : Used := Id.run do
  let mut todo := [root]
  let mut seen : NameSet := {}
  let mut out : Used := {}
  while true do
    let e :: rest := todo | break
    todo := rest
    for f in (collectFVars {} e).fvarIds do out := { out with fvars := out.fvars.insert f.name }
    for c in e.getUsedConstants do
      if out.constants.contains c then continue
      out := { out with constants := out.constants.insert c }
      if isLocal env c && inside c then
        if let some i := env.find? c then
          todo := i.type :: todo
          if let some v := i.value? (allowOpaque := true) then todo := v :: todo
    for m in (e.collectMVars {}).result do
      if stop.contains m.name then
        out := { out with opened := out.opened.insert m.name }
      else if !seen.contains m.name then
        seen := seen.insert m.name
        if let some v := mctx.eAssignment.find? m then todo := v :: todo
        else if let some d := mctx.dAssignment.find? m then
          todo := .mvar d.mvarIdPending :: todo
  return out

def names (s : NameSet) : Json := Json.arr (s.toArray.map (Json.str ∘ toString))

def constantJson (env : Environment) (n : Name) : MetaM Json := do
  let some info := env.find? n | return Json.null
  let kind :=
    if isClass env n then "class" else if isStructure env n then "structure" else
    match info with
    | .thmInfo _ => "theorem" | .axiomInfo _ => "axiom" | .inductInfo _ => "inductive"
    | .ctorInfo _ => "constructor" | .recInfo _ => "recursor" | _ => "definition"
  let module := match env.getModuleIdxFor? n with
    | some i => Json.str (toString env.header.moduleNames[i.toNat]!)
    | none => Json.null
  let doc := match ← findDocString? env n with | some d => Json.str d | none => Json.null
  return Json.mkObj [
    ("name", toString n), ("kind", kind), ("module", module), ("doc", doc),
    ("type", ← pp info.type), ("internal", n.isInternalDetail), ("instance", ← isInstance n),
    ("uses", names (used env {} {} (fun _ => true) info.type).constants)]

def run (source target : String) (theoremName : Name) : MetaM Unit := do
  let input ← IO.FS.readFile source
  let ictx := Parser.mkInputContext input source
  let (_, pstate, _) ← Parser.parseHeader ictx
  let st ← IO.processCommands ictx pstate (Command.mkState (← getEnv) {} {})
  if st.commandState.messages.hasErrors then throwError "the archived source has errors"
  let env := st.commandState.env
  let some thm := env.find? theoremName | throwError "no theorem {theoremName}"
  let mut acc : Acc := {}
  for t in st.commandState.infoState.trees do acc := ((collect none t).run acc).2
  let mut steps := #[]
  let mut constants : NameSet := {}
  for r in acc.steps do
    let mut stop : NameSet := {}
    for o in acc.steps do
      let nested := r.start ≤ o.start && o.stop ≤ r.stop && (o.start, o.stop) != (r.start, r.stop)
      for g in o.info.goalsBefore do
        if nested || !r.info.goalsBefore.contains g then stop := stop.insert g.name
    let mut u : Used := {}
    for g in r.info.goalsBefore do
      let v := used env r.info.mctxAfter (stop.insertMany (r.info.goalsAfter.map (·.name)))
        (·.isInternalDetail) (.mvar g)
      u := ⟨u.constants.insertMany v.constants, u.fvars.insertMany v.fvars,
        u.opened.insertMany v.opened⟩
    let thms := u.constants.toArray.filter fun c =>
      !(isLocal env c && c.isInternalDetail) &&
        (env.find? c matches some (.thmInfo _) | some (.axiomInfo _))
    constants := constants.insertMany thms
    let before ← { r.ctx with mctx := r.info.mctxBefore }.runMetaM {}
      (r.info.goalsBefore.mapM goalJson)
    let after ← { r.ctx with mctx := r.info.mctxAfter }.runMetaM {}
      (r.info.goalsAfter.mapM goalJson)
    steps := steps.push <| Json.mkObj [
      ("start", r.start), ("stop", r.stop), ("kind", toString r.info.stx.getKind),
      ("declaration", toString (r.ctx.parentDecl?.getD .anonymous)),
      ("goals_before", Json.arr before.toArray), ("goals_after", Json.arr after.toArray),
      ("solved", Json.arr ((r.info.goalsBefore.filter (solved r.info)).map
        (fun g => Json.str (toString g.name))).toArray),
      ("opened", names u.opened), ("hypotheses", names u.fvars),
      ("theorems", Json.arr (thms.map (Json.str ∘ toString)))]
  let whole := (used env {} {} (fun _ => true) (thm.value! (allowOpaque := true))).constants
  let wholeThms := whole.toArray.filter fun c =>
    !(isLocal env c && c.isInternalDetail) &&
      (env.find? c matches some (.thmInfo _) | some (.axiomInfo _))
  constants := constants.insertMany wholeThms
  let statement := (used env {} {} (fun _ => true) thm.type).constants
  constants := constants.insertMany statement
  for (_, n) in acc.cited do
    constants := constants.insert n
    if let some i := env.find? n then
      constants := constants.insertMany (used env {} {} (fun _ => true) i.type).constants
  let table ← withEnv env <| constants.toArray.mapM (constantJson env)
  let cited := acc.cited.map fun (p, n) =>
    Json.mkObj [("position", p), ("name", toString n)]
  IO.FS.writeFile target <| Json.compress <| Json.mkObj [
    ("statement", ← withEnv env (pp thm.type)), ("steps", Json.arr steps),
    ("cited", Json.arr cited), ("theorems", Json.arr (wholeThms.map (Json.str ∘ toString))),
    ("statement_constants", names statement), ("constants", Json.arr table)]

end MathlabSteps
"""
"""Lean program that elaborates the archived source again and writes its tactic record."""


class StepExtractionError(RuntimeError):
    """The proof is not accepted, or Lean could not read its steps."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- what Lean writes ---------------------------------------------------------------------------


class _RawHypothesis(_Model):
    id: str
    name: str
    type: str


class _RawGoal(_Model):
    id: str
    target: str
    hypotheses: tuple[_RawHypothesis, ...]


class _RawStep(_Model):
    start: int
    stop: int
    kind: str
    declaration: str
    goals_before: tuple[_RawGoal, ...]
    goals_after: tuple[_RawGoal, ...]
    solved: tuple[str, ...]
    """Goals this run assigned, completely or up to the goals it opened."""
    opened: tuple[str, ...]
    """Goals left to other steps, found in the proof term."""
    hypotheses: tuple[str, ...]
    theorems: tuple[str, ...]


class _RawCitation(_Model):
    position: int
    name: str


class _RawConstant(_Model):
    name: str
    kind: str
    module: str | None
    doc: str | None
    type: str
    internal: bool
    instance: bool
    uses: tuple[str, ...]


class _RawExport(_Model):
    statement: str
    steps: tuple[_RawStep, ...]
    cited: tuple[_RawCitation, ...]
    theorems: tuple[str, ...]
    statement_constants: tuple[str, ...]
    constants: tuple[_RawConstant, ...]


# --- result -------------------------------------------------------------------------------------


class Hypothesis(_Model):
    name: str
    type: str


class Goal(_Model):
    target: str
    hypotheses: tuple[Hypothesis, ...]


class UsedHypothesis(Hypothesis):
    introduced_by: int | None
    """Index of the step the hypothesis comes from; ``None`` if the statement provides it."""


class Premise(_Model):
    """A theorem or axiom a step relies on."""

    name: str
    type: str
    module: str | None
    """Library module; ``None`` if the proof itself declares it."""
    kind: str
    cited: bool
    """Written in the source; ``False`` if a tactic found it."""


class ProofStep(_Model):
    index: int = Field(ge=0)
    parent: int | None
    """The step whose text contains this one."""
    declaration: str
    tactic: str
    """Lean's syntax kind, or ``term`` for a proof without tactics."""
    text: str
    line: int = Field(ge=1)
    """Line in the archived source."""
    goals_before: tuple[Goal, ...]
    goals_after: tuple[Goal, ...]
    opened_by: tuple[int, ...]
    proved_by: tuple[int, ...]
    hypotheses: tuple[UsedHypothesis, ...]
    premises: tuple[Premise, ...]

    @property
    def depends_on(self) -> tuple[int, ...]:
        """Earlier steps this one builds on: they opened its goal or gave it a hypothesis."""
        sources = {h.introduced_by for h in self.hypotheses if h.introduced_by is not None}
        return tuple(sorted(sources | set(self.opened_by)))


class Concept(_Model):
    name: str
    object_class: ObjectClass
    type: str
    module: str | None
    doc: str | None
    in_statement: bool
    """Used by the statement; ``False`` if only a cited theorem brings it in."""


class ProofSteps(_Model):
    """Accepted steps and concepts of one archived proof."""

    verification_result_id: UUID
    formal_statement_id: UUID
    statement_hash: str
    theorem: str
    statement: str
    steps: tuple[ProofStep, ...]
    premises: tuple[Premise, ...]
    """Every theorem and axiom the whole proof uses directly."""
    concepts: tuple[Concept, ...]


StepRunner = Callable[[str, str, tuple[str, ...], str, SandboxLimits], str]
"""``(image, source, imports, theorem, limits) -> JSON``; the default is ``run_extraction``."""


def run_extraction(
    image: str, source: str, imports: tuple[str, ...], theorem: str, limits: SandboxLimits
) -> str:
    """Elaborate ``source`` in a fresh sandbox and return the JSON record of its tactics.

    Raises:
        StepExtractionError: If Lean fails, times out or writes no record.
    """
    header = "".join(f"import {name}\n" for name in dict.fromkeys((*imports, "Lean")))
    call = (
        f"#eval MathlabSteps.run {json.dumps(f'{WORKDIR}/{SOURCE_NAME}')} "
        f"{json.dumps(f'{WORKDIR}/{EXPORT_NAME}')} "
        f"{json.dumps(theorem, ensure_ascii=False)}.toName\n"
    )
    with tempfile.TemporaryDirectory(prefix="mathlab-steps-") as tmp:
        work = Path(tmp)
        (work / SOURCE_NAME).write_text(source, encoding="utf-8")
        (work / SCRIPT_NAME).write_text(header + EXPORT_SCRIPT + call, encoding="utf-8")
        result = run_sandboxed(image, [LEAN_CHECK, f"{WORKDIR}/{SCRIPT_NAME}"], work, limits)
        export = work / EXPORT_NAME
        # The proof is untrusted: a link it left behind must not make the host read another file.
        if result.exit_code != 0 or export.is_symlink() or not export.is_file():
            detail = (result.stdout + result.stderr)[-2000:]
            raise StepExtractionError(f"step extraction failed ({result.exit_code}): {detail}")
        return export.read_text(encoding="utf-8")


def _contains(outer: _RawStep, inner: _RawStep) -> bool:
    return outer.start <= inner.start and inner.stop <= outer.stop


def _accepted(runs: tuple[_RawStep, ...]) -> list[_RawStep]:
    """The runs, in order of execution, whose result is part of the proof.

    Lean also records alternatives that ``first`` or ``try`` took back. A goal assigned once is
    never open again, so if a later, separate run assigns the same goal, the earlier one was taken
    back, and with it every run on a goal it opened.
    """
    dropped: set[str] = set()
    accepted = []
    for i, run in enumerate(runs):
        taken_back = any(
            set(run.solved) & set(later.solved)
            and not _contains(run, later)
            and not _contains(later, run)
            for later in runs[i + 1 :]
        )
        if taken_back or {g.id for g in run.goals_before} & dropped:
            dropped |= set(run.opened)
        else:
            accepted.append(run)
    return accepted


def _merged(steps: Iterable[_RawStep]) -> list[_RawStep]:
    """One step per source range, in source order, containing steps first.

    ``t <;> s`` and ``all_goals s`` run the same text once per goal.
    """
    by_range: dict[tuple[int, int], _RawStep] = {}
    for step in steps:
        key = (step.start, -step.stop)
        known = by_range.get(key)
        if known is None:
            by_range[key] = step
            continue
        fields = ("goals_before", "goals_after", "solved", "opened", "hypotheses", "theorems")
        by_range[key] = known.model_copy(
            update={f: tuple(dict.fromkeys(getattr(known, f) + getattr(step, f))) for f in fields}
        )
    return [by_range[key] for key in sorted(by_range)]


def _premise(constant: _RawConstant, cited: bool) -> Premise:
    return Premise(
        name=constant.name,
        type=constant.type,
        module=constant.module,
        kind=constant.kind,
        cited=cited,
    )


def _premises(
    names: Iterable[str], cited: set[str], constants: dict[str, _RawConstant]
) -> tuple[Premise, ...]:
    """Theorems and axioms among ``names``, those written in the source first."""
    known = [constants[n] for n in {*names, *cited} if n in constants]
    chosen = [_premise(c, c.name in cited) for c in known if c.kind in THEOREM_KINDS]
    return tuple(sorted(chosen, key=lambda p: (not p.cited, p.name)))


def _goals(goals: Iterable[_RawGoal]) -> tuple[Goal, ...]:
    return tuple(
        Goal(
            target=g.target,
            hypotheses=tuple(Hypothesis(name=h.name, type=h.type) for h in g.hypotheses),
        )
        for g in goals
    )


def _steps(
    raw: list[_RawStep],
    citations: dict[int, set[str]],
    constants: dict[str, _RawConstant],
    source: bytes,
) -> tuple[ProofStep, ...]:
    opener = {goal: i for i, step in enumerate(raw) for goal in step.opened}
    around = [[j for j, o in enumerate(raw[:i]) if _contains(o, s)] for i, s in enumerate(raw)]
    parents = [a[-1] if a else None for a in around]
    opened_by: list[tuple[int, ...]] = []
    for i, step in enumerate(raw):
        # ``exact f (by simp)`` and ``calc`` build their term without a trace of the inner goal;
        # then the step around it opened the goal.
        openers = {
            parents[i] if opener.get(g.id, i) == i else opener[g.id] for g in step.goals_before
        }
        opened_by.append(tuple(sorted(o for o in openers if o is not None)))
    nested_theorems = [
        {t for j, o in enumerate(raw) if i in around[j] for t in o.theorems}
        for i in range(len(raw))
    ]
    visible = [{h.id for g in s.goals_before for h in g.hypotheses} for s in raw]

    def origin(index: int, hypothesis: str) -> int | None:
        """The step that introduced ``hypothesis``: walk up until it is no longer visible."""
        seen = {index}
        while True:
            above = [i for i in opened_by[index] if i not in seen]
            if not above:
                return None
            holding = [i for i in above if hypothesis in visible[i]]
            if not holding:
                return above[0]
            index = holding[0]
            seen.add(index)

    steps = []
    for i, step in enumerate(raw):
        known = {h.id: h for g in step.goals_before for h in g.hypotheses}
        steps.append(
            ProofStep(
                index=i,
                parent=parents[i],
                declaration=step.declaration,
                tactic=step.kind,
                text=source[step.start : step.stop].decode("utf-8"),
                line=source.count(b"\n", 0, step.start) + 1,
                goals_before=_goals(step.goals_before),
                goals_after=_goals(step.goals_after),
                opened_by=opened_by[i],
                proved_by=tuple(j for j, openers in enumerate(opened_by) if i in openers),
                hypotheses=tuple(
                    UsedHypothesis(name=h.name, type=h.type, introduced_by=origin(i, id_))
                    for id_, h in known.items()
                    if id_ in step.hypotheses
                ),
                premises=_premises(
                    set(step.theorems) - nested_theorems[i], citations.get(i, set()), constants
                ),
            )
        )
    return tuple(steps)


def _concepts(export: _RawExport, cited: set[str]) -> tuple[Concept, ...]:
    constants = {c.name: c for c in export.constants}
    in_statement = set(export.statement_constants)
    added = {
        u for n in cited if n in constants and constants[n].kind in THEOREM_KINDS
        for u in constants[n].uses
    }  # fmt: skip
    found = [
        Concept(
            name=c.name,
            object_class=(ObjectClass.CONCEPT if c.kind in TYPE_KINDS else ObjectClass.DEFINITION),
            type=c.type,
            module=c.module,
            doc=c.doc,
            in_statement=c.name in in_statement,
        )
        for c in (constants[n] for n in in_statement | added if n in constants)
        if c.kind in CONCEPT_KINDS and not c.instance and not c.internal and c.name not in NUMERALS
    ]
    return tuple(sorted(found, key=lambda c: (not c.in_statement, c.name)))


def extract_steps(
    store: ArtifactStore,
    result: VerificationResult,
    *,
    runner: StepRunner = run_extraction,
    image: str | None = None,
) -> ProofSteps:
    """The accepted steps with their dependencies and the concepts of an archived proof.

    Args:
        store: Store holding the archive of ``result``.
        result: A complete verification result; only accepted proofs have accepted steps.
        runner: Runs Lean; a fresh sandbox by default.
        image: Overrides the recorded image name, e.g. a locally retagged copy.

    Raises:
        StepExtractionError: If ``result`` is not complete or Lean cannot read the proof.
        ArchiveError, ArtifactNotFoundError, ArtifactIntegrityError: If the archive is incomplete.
    """
    if not is_complete(result):
        raise StepExtractionError(f"verification result {result.id} accepts no proof")
    manifest = load_manifest(store, result)
    source = store.get(manifest.source)
    text = source.decode("utf-8")
    # A proof of an equivalent form (F-04.12) reaches the target through its own theorem.
    theorem = (
        GOAL_NAME if f"\ntheorem {GOAL_NAME} :" in text else theorem_name(manifest.target.lean_code)
    )
    answer = runner(
        image or manifest.image, text, manifest.target.imports, theorem, manifest.limits
    )
    try:
        export = _RawExport.model_validate_json(answer)
    except ValidationError as error:
        raise StepExtractionError(f"unreadable step record: {error}") from error

    constants = {c.name: c for c in export.constants}
    # Definitions in the context of the statement (F-04.20) are not part of the proof.
    context, _ = split_context(manifest.target.lean_code)
    begin = text.index(context) + len(context) if context else 0
    begin_bytes = len(text[:begin].encode("utf-8"))
    raw = _merged(_accepted(tuple(s for s in export.steps if s.start >= begin_bytes)))
    in_proof = [c for c in export.cited if c.position >= begin_bytes]
    citations: dict[int, set[str]] = {}
    for citation in in_proof:
        around = [i for i, s in enumerate(raw) if s.start <= citation.position < s.stop]
        if around:
            citations.setdefault(around[-1], set()).add(citation.name)
    # ``#print axioms`` at the end of the file names the theorem itself.
    cited = {c.name for c in in_proof} - {theorem}
    used = set(export.theorems)
    cited_in_proof = {n for n in cited if n in used} | set().union(*citations.values())
    steps = _steps(raw, citations, constants, source)
    premises = _premises(used, cited_in_proof, constants)
    if not steps:
        position = text.find(manifest.proof_code, begin)
        steps = (
            ProofStep(
                index=0,
                parent=None,
                declaration=theorem,
                tactic=TERM,
                text=manifest.proof_code,
                line=text.count("\n", 0, max(position, 0)) + 1,
                goals_before=(Goal(target=export.statement, hypotheses=()),),
                goals_after=(),
                opened_by=(),
                proved_by=(),
                hypotheses=(),
                premises=premises,
            ),
        )
    return ProofSteps(
        verification_result_id=result.id,
        formal_statement_id=result.formal_statement_id,
        statement_hash=manifest.statement_hash,
        theorem=theorem,
        statement=export.statement,
        steps=steps,
        premises=premises,
        concepts=_concepts(export, cited_in_proof),
    )
