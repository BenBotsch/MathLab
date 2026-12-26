# ruff: noqa: RUF001  (Lean notation)

"""General auxiliary lemmas out of an accepted proof (ARCH §19 phase 6; F-25.08).

``extract_lemmas`` reads a formally accepted proof from the verification archive (F-04.07) and lets
Lean elaborate the archived source once more in the sandbox. Every ``have`` of the proof that
states its type is a candidate. Lean elaborates its proof again without the rest of the main
proof, collects the variables and hypotheses this proof really uses, and prints a theorem with
exactly these as binders. Leaving out what is not used is what makes the lemma more general than
the place it comes from. The printed text is read back, so it means the statement of the proof.

A candidate is passed over, with the reason, if it is not worth an entry or cannot stand alone:

======================  =====================================================================
Reason                  Meaning
======================  =====================================================================
``UNREADABLE``          Lean cannot form a closed statement from it
``PROOF_NOT_SEPARABLE`` its proof does not work without the main proof around it
``LIBRARY_INSTANCE``    it is one library fact or hypothesis applied to what is at hand
``NOT_GENERAL``         it speaks about fixed values only, without variable or hypothesis
``SAME_AS_ORIGIN``      it states what the main theorem states
``NOT_PRINTABLE``       no printed form means the same statement again
``DUPLICATE``           an earlier candidate has the same statement
======================  =====================================================================

Steps without a stated type (``obtain``, ``calc`` lines, ``have := …``) are not looked at, and the
main theorem itself is not generalized.

A candidate is a proposal like the lemma of a model reply. The extraction gives no verdict: the
statement and its proof have to pass the checker on their own (``LEMMA`` obligation, F-04.08). The
archived source is untrusted code and runs under the limits of the original check.

That code runs in the process that writes the record, so it can write a record of its own. The host
therefore takes a printed statement only if it can be nothing but the signature of one theorem
(``_is_signature``). A forged record can then still propose a statement the proof does not contain,
but the checker decides about exactly the statement that is shown.
"""

import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from mathlab.core.entities import VerificationResult
from mathlab.core.epistemic import is_complete
from mathlab.core.lean_context import join_source, split_context
from mathlab.engines.lean_check import (
    EQUIV_NAME,
    GOAL_NAME,
    LEAN_CHECK,
    SOURCE_NAME,
    theorem_name,
)
from mathlab.engines.sandbox import WORKDIR, SandboxLimits, run_sandboxed
from mathlab.engines.verification_archive import load_manifest
from mathlab.proofs.lemmas import LemmaCandidate
from mathlab.storage.artifacts import ArtifactStore

SCRIPT_NAME = "LemmaExport.lean"
EXPORT_NAME = "lemmas.json"
DUPLICATE = "DUPLICATE"

MAX_EXAMINED = 40
"""Candidates of one proof Lean looks at; the others are counted as omitted."""
MAX_ACCEPTED = 20
"""Lemmas one proof may give; the others are counted as omitted."""

MAX_RECORD_BYTES = 4_000_000
"""Largest record the host reads; the limits above keep an honest one far below."""
NOT_PRINTABLE = "NOT_PRINTABLE"

_NAME_CHAR = re.compile(r"[^A-Za-z0-9_]")

EXPORT_SCRIPT = r"""
open Lean Meta Elab

namespace MathlabLemmas

/-- A `have` that states its type: where it stands, the position of its name and the name. -/
structure Subproof where
  start : Nat
  stop : Nat
  binder : Nat
  name : Name

structure Binder where
  position : Nat
  ctx : ContextInfo
  info : TermInfo

partial def subproofs (stx : Syntax) : Array Subproof := Id.run do
  let mut out := #[]
  if stx.getKind == `Lean.Parser.Tactic.tacticHave__ || stx.getKind == `Lean.Parser.Term.have then
    let decl := stx[2][0]
    if decl.getKind == `Lean.Parser.Term.letIdDecl ||
        decl.getKind == `Lean.Parser.Term.letEqnsDecl then
      let id := decl[0][0]
      if let .original .. := stx[0].getHeadInfo then
        if let (some a, some b, some p) :=
            (stx[0].getPos? true, stx[2].getTailPos? true, id.getPos?) then
          if decl[2].getNumArgs > 0 then
            let name := if id.isIdent then id.getId else `this
            out := out.push ⟨a.byteIdx, b.byteIdx, p.byteIdx, name⟩
  for arg in stx.getArgs do out := out ++ subproofs arg
  return out

/-- The names of the theorems a command declares. -/
partial def declared (stx : Syntax) : Array Name := Id.run do
  let mut out := #[]
  if stx.getKind == `Lean.Parser.Command.theorem then out := out.push stx[1][0].getId
  for arg in stx.getArgs do out := out ++ declared arg
  return out

/-- The commands that prove the statement: the first theorem, and the equivalence to the target if
another form was proved. A proof text may declare more, which the statement does not rest on. -/
def proving (commands : Array Syntax) (begin : Nat) (equivalence : Name) : Array Syntax := Id.run do
  let mut out := #[]
  for command in commands do
    if (command.getPos?.map (·.byteIdx)).getD 0 < begin then continue
    let names := declared command
    if (out.isEmpty && !names.isEmpty) || names.contains equivalence then out := out.push command
  return out

partial def binders (ctx? : Option ContextInfo) (t : InfoTree) : StateM (Array Binder) Unit := do
  match t with
  | .context i t => binders (i.mergeIntoOuter? ctx?) t
  | .hole _ => return
  | .node info ts =>
    if let (some ctx, .ofTermInfo ti) := (ctx?, info) then
      if let (true, .fvar _, some p) := (ti.isBinder, ti.expr, ti.stx.getPos?) then
        modify (·.push ⟨p.byteIdx, ctx, ti⟩)
    for t in ts do binders ctx? t

/-- The same statement has the same level names, whoever chose them. -/
def canonicalLevels (e : Expr) : Expr :=
  let ps := (collectLevelParams {} e).params
  e.instantiateLevelParams ps.toList (ps.toList.mapIdx fun i _ => .param (.mkSimple s!"level_{i}"))

def text (e : Expr) : MetaM String := do
  let s := (← ppExpr e).pretty 100000
  return " ".intercalate ((s.splitOn "\n").map (·.trimAscii.toString))

/-- `Type u_1` names a level the new theorem does not have. -/
def anyLevel (s : String) : String := Id.run do
  let mut out := s
  for i in [0:10] do
    for sort in ["Type", "Sort"] do
      out := out.replace s!"{sort} u_{i}" s!"{sort}*"
  return out

/-- Pretty-printing options to try until the text means the same statement again. -/
def printings : List (Options → Options) := [
  id,
  fun o => (o.setBool `pp.numericTypes true).setBool `pp.funBinderTypes true,
  fun o => ((o.setBool `pp.numericTypes true).setBool `pp.funBinderTypes true).setBool
    `pp.coercions.types true]

def parseTerm (s : String) : MetaM Syntax := do
  match Parser.runParserCategory (← getEnv) `term s with
  | .ok stx => return stx
  | .error e => throwError e

def elabText (s : String) (type? : Option Expr) : MetaM Expr := do
  let stx ← parseTerm s
  Term.TermElabM.run' <| Term.withoutErrToSorry do
    let e ← match type? with
      | some t => Term.elabTermEnsuringType stx t
      | none => Term.elabType stx
    Term.synthesizeSyntheticMVarsNoPostponing
    let e ← instantiateMVars e
    if e.hasExprMVar || e.hasSorry then throwError "incomplete"
    return e

/-- What `have h : T := v; h` proves with: `v`. -/
partial def inner (e : Expr) : Expr :=
  match e with
  | .mdata _ e => inner e
  | .letE _ _ v b _ => inner (b.instantiate1 v)
  | .app .. => let r := e.headBeta; if r == e then e else inner r
  | e => e

/-- Everything `e` needs from the context; the value of a local definition is left out. -/
partial def needed (lctx : LocalContext) (todo : List FVarId) (seen : FVarIdSet) :
    MetaM FVarIdSet := do
  match todo with
  | [] => return seen
  | f :: rest =>
    if seen.contains f then needed lctx rest seen else
    let some d := lctx.find? f | throwError "unknown variable"
    let t ← instantiateMVars d.type
    needed lctx ((collectFVars {} t).fvarIds.toList ++ rest) (seen.insert f)

/-- One library fact applied to what is at hand: the graph gains nothing from it. -/
def isLibraryInstance (value : Expr) : MetaM Bool := lambdaTelescope value fun _ body => do
  let env ← getEnv
  let body := body.consumeMData.headBeta
  let head := body.getAppFn
  let known := match head with
    | .const c _ => (env.getModuleIdxFor? c).isSome
    | .fvar _ => true
    | _ => false
  if !known then return false
  let args := body.getAppArgs
  let params := (← getFunInfoNArgs head args.size).paramInfo
  for h : i in [0:args.size] do
    if (params[i]?.map (·.isInstImplicit)).getD false then continue
    if !(← isProof args[i]) then continue
    if args[i].getUsedConstants.any fun c =>
        env.find? c matches some (.thmInfo _) | some (.axiomInfo _) then return false
  return true

structure Candidate where
  binders : String
  conclusion : String
  proof : String

/-- The statement of a subproof with exactly the hypotheses it uses, or why it is no lemma. -/
def candidate (thm : Expr) (proof : String) (fvar : FVarId) :
    MetaM (Except String Candidate) := do
  let some own := (← getLCtx).find? fvar | return .error "UNREADABLE"
  let type ← instantiateMVars own.type
  if type.hasExprMVar then return .error "UNREADABLE"
  let mut lctx := (← getLCtx).erase fvar
  let mut insts : LocalInstances := #[]
  for d in lctx do
    if !d.isImplementationDetail then
      if let some c ← isClass? d.type then insts := insts.push ⟨c, d.toExpr⟩
  let value ← try withLCtx lctx insts (elabText proof (some type))
    catch _ => return .error "PROOF_NOT_SEPARABLE"
  let value := inner value
  if ← withLCtx lctx insts (isLibraryInstance value) then return .error "LIBRARY_INSTANCE"
  let roots := (collectFVars (collectFVars {} type) value).fvarIds.toList
  let keep ← needed lctx roots {}
  let decls := lctx.foldl (init := #[]) fun out d =>
    if keep.contains d.fvarId then out.push d else out
  if decls.any (·.isImplementationDetail) then return .error "PROOF_NOT_SEPARABLE"
  if decls.isEmpty && !type.isForall then return .error "NOT_GENERAL"
  -- A context of the used entries only, each under a name the source can write.
  let mut small : LocalContext := {}
  let mut smallInsts : LocalInstances := #[]
  let mut taken : NameSet := {}
  for h : i in [0:decls.size] do
    let d := decls[i]
    let later := decls.extract (i + 1) decls.size
    let mut name := d.userName
    if name.hasMacroScopes || later.any (·.userName == name) then
      let base := name.eraseMacroScopes.toString
      let mut n := 1
      while taken.contains (.mkSimple s!"{base}_{n}") ||
          decls.any (·.userName == .mkSimple s!"{base}_{n}") do n := n + 1
      name := .mkSimple s!"{base}_{n}"
    taken := taken.insert name
    let t ← instantiateMVars d.type
    if t.hasExprMVar then return .error "UNREADABLE"
    small := small.mkLocalDecl d.fvarId name t d.binderInfo
    if let some c ← isClass? t then smallInsts := smallInsts.push ⟨c, d.toExpr⟩
  withLCtx small smallInsts do
    let expected ← mkForallFVars (decls.map (·.toExpr)) type
    if !(← isTypeCorrect expected) then return .error "UNREADABLE"
    let closed := canonicalLevels expected
    if ← withReducible (isDefEq closed (canonicalLevels thm)) then return .error "SAME_AS_ORIGIN"
    for options in printings do
      let printed ← withOptions options do
        let mut groups : Array (BinderInfo × Array String × String) := #[]
        for d in small do
          let t := anyLevel (← text d.type)
          let n := toString (Lean.mkIdent d.userName)
          let n := if n.startsWith "`" then d.userName.toString else n
          match groups.back? with
          | some (b, ns, t') =>
            if b == d.binderInfo && t == t' && b != .instImplicit then
              groups := groups.pop.push (b, ns.push n, t)
            else groups := groups.push (d.binderInfo, #[n], t)
          | none => groups := groups.push (d.binderInfo, #[n], t)
        let shown := groups.map fun (b, ns, t) =>
          let names := " ".intercalate ns.toList
          match b with
          | .default => s!"({names} : {t})"
          | .implicit => "{" ++ s!"{names} : {t}" ++ "}"
          | .strictImplicit => s!"⦃{names} : {t}⦄"
          | .instImplicit => s!"[{t}]"
        return (" ".intercalate shown.toList, anyLevel (← text type))
      let same ← try
          let whole := if decls.isEmpty then printed.2 else s!"∀ {printed.1}, {printed.2}"
          let again ← withLCtx {} #[] (elabText whole none)
          withLCtx {} #[] <| withReducible (isDefEq closed (canonicalLevels again))
        catch _ => pure false
      if same then return .ok ⟨printed.1, printed.2, proof⟩
    return .error "NOT_PRINTABLE"

def run (source target : String) (theoremName equivalence : Name) (begin examine accept : Nat) :
    MetaM Unit := do
  let input ← IO.FS.readFile source
  let ictx := Parser.mkInputContext input source
  let (_, pstate, _) ← Parser.parseHeader ictx
  let st ← IO.processCommands ictx pstate (Command.mkState (← getEnv) {} {})
  if st.commandState.messages.hasErrors then throwError "the archived source has errors"
  let some thm := st.commandState.env.find? theoremName | throwError "no theorem {theoremName}"
  let mut found : Array Binder := #[]
  for t in st.commandState.infoState.trees do found := ((binders none t).run found).2
  let mut out := #[]
  let mut seen : NameSet := {}
  let mut examined := 0
  let mut accepted := 0
  let mut omitted := 0
  for s in (proving st.commands begin equivalence).flatMap subproofs do
    let column := (ictx.fileMap.toPosition ⟨s.start⟩).column
    let pad := "".pushn ' ' column
    let have_ := String.Pos.Raw.extract input ⟨s.start⟩ ⟨s.stop⟩
    let proof := s!"by\n{pad}{have_}\n{pad}exact {s.name}"
    for b in found do
      if b.position != s.binder || seen.contains b.info.expr.fvarId!.name then continue
      seen := seen.insert b.info.expr.fvarId!.name
      -- Lean binds the name of a recursive `have` a second time; data is no lemma.
      let proposition ← try
          b.ctx.runMetaM b.info.lctx do isProp (← instantiateMVars (← b.info.expr.fvarId!.getType))
        catch _ => pure false
      if !proposition then continue
      if examined ≥ examine || accepted ≥ accept then
        omitted := omitted + 1
        continue
      examined := examined + 1
      let answer ← try
          b.ctx.runMetaM b.info.lctx (candidate thm.type proof b.info.expr.fvarId!)
        catch _ => pure (.error "UNREADABLE")
      if answer matches .ok _ then accepted := accepted + 1
      out := out.push <| Json.mkObj <| [("name", toJson (toString s.name)), ("start", s.start)] ++
        match answer with
        | .error reason => [("reason", toJson reason)]
        | .ok c => [("binders", toJson c.binders), ("conclusion", toJson c.conclusion),
            ("proof", toJson c.proof)]
  IO.FS.writeFile target <| Json.compress <| Json.mkObj [
    ("candidates", Json.arr out), ("omitted", omitted)]

end MathlabLemmas
"""


class LemmaExtractionError(RuntimeError):
    """The lemmas of a proof could not be read."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _RawCandidate(_Model):
    name: str = Field(max_length=500)
    start: int = Field(ge=0)
    reason: (
        Literal[
            "UNREADABLE",
            "PROOF_NOT_SEPARABLE",
            "LIBRARY_INSTANCE",
            "NOT_GENERAL",
            "SAME_AS_ORIGIN",
            "NOT_PRINTABLE",
        ]
        | None
    ) = None
    binders: str | None = None
    conclusion: str | None = Field(default=None, min_length=1)
    proof: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _lemma_or_reason(self) -> Self:
        parts = (self.binders, self.conclusion, self.proof)
        if any(p is None for p in parts) if self.reason is None else any(parts):
            raise ValueError("a candidate has either a statement with proof or a reason")
        return self


class _RawExport(_Model):
    candidates: tuple[_RawCandidate, ...] = Field(max_length=MAX_EXAMINED)
    omitted: int = Field(ge=0)


@dataclass(frozen=True)
class PassedOver:
    """A ``have`` that gives no lemma."""

    name: str
    """Its name in the proof."""
    reason: str


@dataclass(frozen=True)
class ExtractedLemmas:
    """Lemma candidates of one proof in source order; none of them is checked."""

    candidates: tuple[LemmaCandidate, ...]
    passed_over: tuple[PassedOver, ...]
    omitted: int
    """Candidates beyond the limits, which nobody looked at."""


LemmaRunner = Callable[[str, str, tuple[str, ...], str, int, int, SandboxLimits], str]
"""``(image, source, imports, theorem, begin, accept, limits) -> JSON``; the default is
``run_lemma_extraction``."""


def run_lemma_extraction(
    image: str,
    source: str,
    imports: tuple[str, ...],
    theorem: str,
    begin: int,
    accept: int,
    limits: SandboxLimits,
) -> str:
    """Elaborate ``source`` in a fresh sandbox and return the JSON record of its candidates.

    ``begin`` is the byte offset the proof starts after, ``accept`` the most lemmas to return.

    Raises:
        LemmaExtractionError: If Lean fails, times out or writes no record.
    """
    header = "".join(f"import {name}\n" for name in dict.fromkeys((*imports, "Lean")))
    call = (
        f"\n#eval MathlabLemmas.run {json.dumps(f'{WORKDIR}/{SOURCE_NAME}')} "
        f"{json.dumps(f'{WORKDIR}/{EXPORT_NAME}')} "
        f"{json.dumps(theorem, ensure_ascii=False)}.toName `{EQUIV_NAME} "
        f"{begin} {MAX_EXAMINED} {accept}\n"
    )
    with tempfile.TemporaryDirectory(prefix="mathlab-lemmas-") as tmp:
        work = Path(tmp)
        # Lean counts positions with LF; a platform newline would shift every excerpt.
        (work / SOURCE_NAME).write_bytes(source.encode("utf-8"))
        (work / SCRIPT_NAME).write_bytes((header + EXPORT_SCRIPT + call).encode("utf-8"))
        result = run_sandboxed(image, [LEAN_CHECK, f"{WORKDIR}/{SCRIPT_NAME}"], work, limits)
        export = work / EXPORT_NAME
        # The proof is untrusted: a link it left behind must not make the host read another file.
        if result.exit_code != 0 or export.is_symlink() or not export.is_file():
            detail = (result.stdout + result.stderr)[-2000:]
            raise LemmaExtractionError(f"lemma extraction failed ({result.exit_code}): {detail}")
        if export.stat().st_size > MAX_RECORD_BYTES:
            raise LemmaExtractionError("lemma extraction failed: the record is too large")
        return export.read_text(encoding="utf-8")


_OPENING = {"(": ")", "[": "]", "{": "}", "⟨": "⟩", "⦃": "⦄"}
_CLOSING = frozenset(_OPENING.values())
_OPAQUE = re.compile(r'--|/-|["«»\x00-\x1f\x7f\u2028\u2029]|\'[^\w\s]\'|\bwhere\b')
"""Comments, strings, quoted names, line breaks and bracket characters could hide something from the
scan below, and ``where`` starts a proof."""


def _is_signature(text: str) -> bool:
    """Whether ``theorem <name> <text> := <proof>`` declares one theorem that ``text`` states.

    A theorem ends its signature with ``:=``, ``where`` or the alternatives ``| … => …``. Without
    any of them outside brackets, no further command can stand in ``text``: Lean reads all of it as
    the signature or rejects it. A few honest statements are refused as well, for example one with
    ``|x|`` before a ``fun``.
    """
    if _OPAQUE.search(text):
        return False
    closing: list[str] = []
    bar = False
    for index, char in enumerate(text):
        if char in _OPENING:
            closing.append(_OPENING[char])
        elif char in _CLOSING:
            if not closing or closing.pop() != char:
                return False
        elif not closing:
            if text.startswith(":=", index) or (bar and text.startswith("=>", index)):
                return False
            bar = bar or char == "|"
    return not closing


def _named(origin: str, name: str, taken: set[str]) -> str:
    """``<origin>_<name>`` as a plain Lean identifier that is not in ``taken``."""
    base = _NAME_CHAR.sub("_", f"{origin}_{name}")
    if not (base[0].isalpha() or base[0] == "_"):
        base = f"lemma_{base}"
    found, count = base, 1
    while found in taken:
        count += 1
        found = f"{base}_{count}"
    return found


def extract_lemmas(
    store: ArtifactStore,
    result: VerificationResult,
    *,
    runner: LemmaRunner = run_lemma_extraction,
    image: str | None = None,
    accept: int = MAX_ACCEPTED,
) -> ExtractedLemmas:
    """The lemma candidates of an archived proof with their own statements and proofs.

    Args:
        store: Store holding the archive of ``result``.
        result: A complete verification result; only an accepted proof gives lemmas.
        runner: Runs Lean; a fresh sandbox by default.
        image: Overrides the recorded image name, e.g. a locally retagged copy.
        accept: The most candidates to return.

    Raises:
        LemmaExtractionError: If ``result`` is not complete or Lean cannot read the proof.
        ArchiveError, ArtifactNotFoundError, ArtifactIntegrityError: If the archive is incomplete.
    """
    if not is_complete(result):
        raise LemmaExtractionError(f"verification result {result.id} accepts no proof")
    manifest = load_manifest(store, result)
    text = store.get(manifest.source).decode("utf-8").replace("\r\n", "\n")
    origin = theorem_name(manifest.target.lean_code)
    # A proof of an equivalent form (F-04.12) reaches the target through its own theorem.
    theorem = GOAL_NAME if f"\ntheorem {GOAL_NAME} :" in text else origin
    # Definitions in the context of the statement (F-04.20) are not part of the proof.
    context, _ = split_context(manifest.target.lean_code.replace("\r\n", "\n"))
    begin = text.index(context) + len(context) if context else 0
    answer = runner(
        image or manifest.image,
        text,
        manifest.target.imports,
        theorem,
        len(text[:begin].encode("utf-8")),
        accept,
        manifest.limits,
    )
    try:
        export = _RawExport.model_validate_json(answer)
    except ValidationError as error:
        raise LemmaExtractionError(f"unreadable lemma record: {error}") from error

    lemmas: list[LemmaCandidate] = []
    passed: list[PassedOver] = []
    names: set[str] = {origin}
    signatures: set[str] = set()
    for raw in export.candidates:
        if raw.reason is not None:
            passed.append(PassedOver(raw.name, raw.reason))
            continue
        assert raw.conclusion is not None and raw.proof is not None  # see _RawCandidate
        signature = " ".join(p for p in (raw.binders, f": {raw.conclusion}") if p)
        if not _is_signature(signature):
            passed.append(PassedOver(raw.name, NOT_PRINTABLE))
            continue
        if signature in signatures:
            passed.append(PassedOver(raw.name, DUPLICATE))
            continue
        signatures.add(signature)
        name = _named(origin, raw.name, names)
        names.add(name)
        statement = join_source(context, f"theorem {name} {signature}")
        lemmas.append(LemmaCandidate(name, statement, raw.proof))
    return ExtractedLemmas(tuple(lemmas), tuple(passed), export.omitted)


__all__ = [
    "MAX_ACCEPTED",
    "MAX_EXAMINED",
    "ExtractedLemmas",
    "LemmaExtractionError",
    "LemmaRunner",
    "PassedOver",
    "extract_lemmas",
    "run_lemma_extraction",
]
