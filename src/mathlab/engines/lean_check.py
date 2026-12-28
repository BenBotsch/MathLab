"""Isolated Lean proof check with axiom report (ARCH §7.3 steps 1 and 2, §13.2, §21).

``LeanChecker`` implements ``VerificationEngine`` as the trusted check (F-04.03): the full Lean
source of statement and proof is written to a fresh working directory and compiled by plain
``lean`` in :func:`mathlab.engines.sandbox.run_sandboxed`, so the check has no network, a read-only
root file system, no capabilities and limits for memory, CPU, processes and time. Unlike the
REPL (F-04.02), nothing survives between two checks.

The image is ``docker/lean.Dockerfile``. ``/home/lean/bin/lean-check`` runs ``lean`` with the
project's ``LEAN_PATH`` baked at build time; ``lake env`` is not usable here because it calls
git. The check runs as the image's unprivileged user ``lean`` (uid 1000), because the Mathlib
build cache is readable only by that user. The read-only root keeps it from changing anything.

Axiom report (F-04.05): after the proof the checker appends ``#print axioms _root_.<name>``
behind a random marker. Only output after the last marker counts, so a proof cannot forge the
report by printing text, and ``_root_`` keeps a ``namespace`` opened by the proof from
redirecting the name. ``AxiomPolicy`` lists the allowed axioms; every other axiom is rejected
and named in the report: ``sorryAx``, custom ``axiom`` declarations and mechanisms with
additional trust such as ``native_decide`` (``Lean.ofReduceBool``, ``Lean.trustCompiler`` and the
``._native.`` auxiliary axioms of Lean 4.2x). The policy is documented in
``docs/reference/lean-axioms.md``. A missing report counts as rejection.

Result:

* time or memory limit exceeded: ``EngineTimeoutError`` (``RESOURCE_EXHAUSTION``),
* ``lean_code`` without ``theorem <name>`` or with a forbidden context (F-04.20):
  ``EngineFailureError`` (``SYNTAX_ERROR``),
* otherwise a ``VerifyResponse``: one valid step only if Lean exits with 0, reports no error and
  no ``sorry``, and the axiom report contains only allowed axioms,
* Docker missing: ``EngineUnavailableError``.

Goal match (F-04.04, ARCH §7.3 step 5, §13.1): before Lean runs, the request is compared with the
``ConfirmedStatement`` that ``targets`` returns for ``request.statement_id``. ``statement_hash``,
the hash of the requested ``lean_code`` under the target's imports and toolchain, and the
checker's toolchain must all match the target. Otherwise the check raises
``EngineFailureError`` with ``SEMANTIC_MISMATCH`` and compiles nothing, so a weakened or changed
statement is rejected even if it would compile. The checked source is then built from the
target's own ``lean_code`` and imports, never from the request. A proof can only append text
after ``:=``, so it cannot change the type of the declared theorem; extra declarations after it
are not the checked theorem, and the axiom query uses ``_root_.<name>``. Without ``targets``
every check is rejected.

Context (F-04.20): ``lean_code`` may start with ``open`` lines, options and definitions, see
:mod:`mathlab.core.lean_context`. They are covered by the statement hash like the theorem itself,
so a changed context is a mismatch. The proof comes after the context and cannot change it: Lean
has elaborated definitions and signature before it reads the proof. An equivalent form has to use
the context of its target.

Controlled equivalent form (F-04.12, ARCH §13.2): a request may prove another statement than the
confirmed one if ``forms`` returns an archived ``EquivalentForm`` for the target and the hash of
the requested ``lean_code``. The form carries its own equivalence proof. The checked file then
states both propositions as definitions before any untrusted text, proves the form, proves
``target ↔ form`` with the archived equivalence proof and derives the target from both::

    def _mathlab_P_target : Prop := <target proposition>
    def _mathlab_P_form : Prop := <form proposition>
    theorem <form> := <proof>
    theorem _mathlab_equiv : _mathlab_P_target ↔ _mathlab_P_form := <equivalence proof>
    theorem _mathlab_goal : _mathlab_P_target := _mathlab_equiv.mpr <form name>

Only an ``Iff`` is accepted, so a one-sided implication does not compile. The axiom report covers
``_mathlab_goal`` and with it the form proof and the equivalence proof. Behind the marker the
checker also prints the type of ``_root_._mathlab_goal`` with ``pp.all``; anything other than
``_mathlab_P_target`` is rejected, so notation defined by a proof cannot change what the goal
states. An accepted response names the equivalence proof (``equivalence: <id>``), and the
``CheckOutcome`` carries the ``EquivalentForm`` for the archive. Without a matching form the
request is rejected with ``SEMANTIC_MISMATCH`` as before.

Untrusted run: the proof can run code while Lean elaborates it, so the output, the axiom report
and the exit code of the check above can all be forged. They can reject a proof but never decide
alone that it holds; the recheck below does that (F-04.25).

Independent recheck (F-04.06, ARCH §7.3 step 4, §13.2): a check that would be complete is
repeated by ``leanchecker``, the kernel replay of the toolchain (formerly ``lean4checker``, Lean
reference "Validating a Lean Proof"). :mod:`mathlab.engines.lean_module` compiles the same source
to an ``.olean`` and checks it where no code of the proof runs: every declaration of the module is
replayed through the kernel, which catches environment manipulation that bypasses the kernel,
e.g. ``debug.skipKernelTC``, the theorem has to state what the target states and only the axioms
of the ``AxiomPolicy`` are accepted. With ``fresh_recheck`` all imports are replayed too, Mathlib
included; that takes far longer than the default limits and is meant for high protection needs. A
failed or aborted recheck turns the response into a rejection, and the ``RecheckReport`` is part
of the ``CheckOutcome`` and the archive (F-04.07).

Independent kernel (F-04.13, ARCH §7.3 step 4, §13.2, ADR-0010): with
``protection=ProtectionLevel.HIGH`` a check that passed the recheck is also checked by ``nanoda``,
an external type checker written in Rust independently of the Lean kernel, as the Lean reference
"Validating a Lean Proof" recommends for high-risk cases. It gets the same module under the same
conditions, exported with all dependencies of the theorem via ``leanexport`` (the exporter
shipped with the toolchain). Both tools ship with the pinned toolchain, so the image needs no
extra download. If nanoda rejects or exceeds its limits, the response is a rejection, so the
proof is never ``VERIFIED``; the ``IndependentCheckReport`` is part of the ``CheckOutcome`` and
the archive.

The sandbox time limit equals
``ctx.timeout_seconds``. Cancellation through ``ctx`` returns at once; the container then ends
at the latest with its time limit.
"""

import asyncio
import json
import re
import tempfile
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.canonical import signature_prop
from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    VerifyRequest,
    VerifyResponse,
    call_engine,
)
from mathlab.core.failures import FailureClass
from mathlab.core.lean_context import split_context, split_scoped, with_proof
from mathlab.core.settings import DEFAULT_LEAN_IMAGE
from mathlab.core.target import ConfirmedStatement, normalize_lean, statement_hash
from mathlab.core.tracing import span
from mathlab.engines.lean_module import (
    LEAN_CHECK,
    MODULE_NAME,
    NANODA_CONFIG,
    check_module,
)
from mathlab.engines.sandbox import WORKDIR, SandboxLimits, SandboxResult, run_sandboxed

IMAGE = DEFAULT_LEAN_IMAGE
LEAN_VERSION = "v4.36.0"
"""Pinned in ``lean/lean-toolchain``."""
TOOLCHAIN = f"leanprover/lean4:{LEAN_VERSION}"
"""Content of ``lean/lean-toolchain``; a confirmed target must name exactly this toolchain."""
RECHECK_TOOL = "leanchecker"
INDEPENDENT_TOOL = "nanoda"
SOURCE_NAME = f"{MODULE_NAME}.lean"
LEAN_USER = "1000:1000"
DEFAULT_LIMITS = SandboxLimits(
    timeout_seconds=300, memory_bytes=8 * 1024**3, cpus=2, pids=256, user=LEAN_USER
)
"""Loading Mathlib needs several GiB; a short proof checks in about 5 s."""

STANDARD_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})
"""The axioms of Lean's standard foundation (Lean reference, "Validating a Lean Proof")."""
EXTRA_TRUST_AXIOMS = frozenset({"Lean.ofReduceBool", "Lean.trustCompiler"})
"""Axioms that make the kernel trust compiled code, e.g. through ``native_decide``."""

_DIAGNOSTIC = re.compile(r"^\S+:\d+:\d+: (error|warning|info)(?:\([^)\s]*\))?: ", re.MULTILINE)
"""``file:line:col: severity:``, since Lean 4.2x optionally with a code: ``error(lean.x):``."""
_SORRY = re.compile(r"declaration uses [`']sorry[`']")
_NAME = re.compile(r"^\s*theorem\s+([^\s(:{\[⦃]+)")
GOAL_NAME = "_mathlab_goal"
TARGET_PROP = "_mathlab_P_target"
FORM_PROP = "_mathlab_P_form"
EQUIV_NAME = "_mathlab_equiv"
_GOAL_TYPE = re.compile(rf"^\S*{GOAL_NAME} : (.+)$", re.MULTILINE)
_AXIOMS = re.compile(r"'(.+?)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])")


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AxiomPolicy(_Model):
    """Axioms a checked proof may depend on; all others lead to rejection."""

    allowed: frozenset[str] = STANDARD_AXIOMS


class AxiomReport(_Model):
    """Axioms of one checked theorem, classified against an ``AxiomPolicy``."""

    theorem: str
    axioms: tuple[str, ...]
    """All axioms in the order Lean printed them."""
    rejected: tuple[str, ...]
    sorry: tuple[str, ...]
    """``sorryAx``: an unfinished proof."""
    extra_trust: tuple[str, ...]
    """Mechanisms that trust more than the kernel, e.g. ``native_decide``."""
    custom: tuple[str, ...]
    """Every other rejected axiom, typically declared with ``axiom`` in the proof."""

    @property
    def accepted(self) -> bool:
        return not self.rejected


MAX_RECHECK_OUTPUT = 4000


class RecheckReport(_Model):
    """Result of the independent recheck of one source (F-04.06)."""

    tool: str = RECHECK_TOOL
    fresh: bool
    """``True`` if all imports were replayed as well."""
    passed: bool
    exit_code: int | None
    timed_out: bool
    output: str
    """Combined stdout and stderr, truncated to the last ``MAX_RECHECK_OUTPUT`` characters."""
    cpu_seconds: float | None = None
    """CPU time of the sandbox run; ``None`` if not measured (F-09.08)."""


class ProtectionLevel(StrEnum):
    """How much a verified proof must withstand (F-04.13)."""

    STANDARD = "STANDARD"
    """Lean check plus ``leanchecker`` recheck."""
    HIGH = "HIGH"
    """Additionally an independent external kernel (``nanoda``)."""


class IndependentCheckReport(_Model):
    """Result of the external kernel check of one theorem (F-04.13)."""

    tool: str = INDEPENDENT_TOOL
    theorem: str
    passed: bool
    exit_code: int | None
    timed_out: bool
    output: str
    """Combined stdout and stderr, truncated to the last ``MAX_RECHECK_OUTPUT`` characters."""
    cpu_seconds: float | None = None
    """CPU time of the sandbox run; ``None`` if not measured (F-09.08)."""


class CheckOutcome(_Model):
    """Everything one check saw, so it can be archived and repeated (F-04.07)."""

    target: ConfirmedStatement
    request: VerifyRequest
    """The request as checked, with the confirmed statement as ``lean_code``."""
    image: str
    limits: SandboxLimits
    policy: AxiomPolicy
    marker: str
    source: str
    """The exact file Lean compiled."""
    result: SandboxResult
    response: VerifyResponse
    axioms: AxiomReport | None
    recheck: RecheckReport | None = None
    """``None`` if the first check already rejected the proof."""
    independent: IndependentCheckReport | None = None
    """``None`` unless the protection level is ``HIGH`` and the recheck passed."""
    equivalence: "EquivalentForm | None" = None
    """The archived equivalence proof if ``request`` proves a controlled equivalent form."""


class EquivalentForm(_Model):
    """A statement other than the confirmed target, with a proof of ``target ↔ form`` (F-04.12)."""

    id: UUID
    target_id: UUID
    target_hash: str
    lean_code: str
    """The form's signature, ``theorem <name> ... : ...`` without proof."""
    form_hash: str
    """``statement_hash`` of ``lean_code`` under the target's imports and toolchain."""
    equivalence_proof: str = Field(min_length=1)
    """Lean proof of ``target proposition ↔ form proposition``, the text after ``:=``."""


def equivalent_form(
    target: ConfirmedStatement, lean_code: str, equivalence_proof: str, *, id: UUID
) -> EquivalentForm:
    """An equivalent form of ``target``; the equivalence is checked with every proof of it.

    Raises:
        ValueError: If ``lean_code`` is no supported signature, has another context than the
            target or equals the target.
    """
    theorem_name(lean_code)
    _require_same_context(target.lean_code, lean_code)
    signature_prop(lean_code)
    form_hash = statement_hash(lean_code, target.imports, target.toolchain)
    if form_hash == target.statement_hash:
        raise ValueError("the form equals the confirmed target")
    return EquivalentForm(
        id=id,
        target_id=target.id,
        target_hash=target.statement_hash,
        lean_code=lean_code,
        form_hash=form_hash,
        equivalence_proof=equivalence_proof,
    )


def _require_same_context(target: str, form: str) -> str:
    """The common context of both statements."""
    context, _ = split_context(target)
    if normalize_lean(split_context(form)[0]) != normalize_lean(context):
        raise ValueError("the form must have the context of the confirmed target")
    return context


CheckOutcome.model_rebuild()

FormLookup = Callable[[UUID, str], EquivalentForm | None]
"""Returns the archived equivalent form for a target id and a form hash, ``None`` if none."""


def equivalence_source(
    target: ConfirmedStatement,
    form: EquivalentForm,
    proof_code: str,
    marker: str,
) -> str:
    """The checked file for a proof of ``form``: see the module docstring."""
    header = "".join(f"import {name}\n" for name in target.imports)
    form_name = theorem_name(form.lean_code)
    context, scoped = split_scoped(_require_same_context(target.lean_code, form.lean_code))
    before = f"{context}\n\n" if context else ""
    each = f"{scoped}\n" if scoped else ""
    _, signature = split_context(form.lean_code)
    return (
        f"{header}\n{before}"
        f"{each}def {TARGET_PROP} : Prop := {signature_prop(target.lean_code)}\n"
        f"{each}def {FORM_PROP} : Prop := {signature_prop(form.lean_code)}\n\n"
        f"{each}{with_proof(signature, proof_code)}\n\n"
        f"{each}theorem {EQUIV_NAME} : {TARGET_PROP} ↔ {FORM_PROP} := {form.equivalence_proof}\n\n"
        f"theorem {GOAL_NAME} : {TARGET_PROP} := {EQUIV_NAME}.mpr _root_.{form_name}\n"
        f'\n#eval IO.println "{marker}"\n'
        f"#print axioms _root_.{GOAL_NAME}\n"
        f"set_option pp.all true in\n#check @_root_.{GOAL_NAME}\n"
    )


def statement_source(target: ConfirmedStatement, theorem: str) -> str:
    """The statement of ``theorem`` as checked for ``target``, without any text of a proof.

    ``theorem`` is the name in the axiom report: the theorem of the target, or ``GOAL_NAME`` for
    a proof of an equivalent form.
    """
    header = "".join(f"import {name}\n" for name in target.imports)
    if theorem != GOAL_NAME:
        return f"{header}\n{with_proof(target.lean_code, 'by sorry')}\n"
    context, scoped = split_scoped(split_context(target.lean_code)[0])
    before = f"{context}\n\n" if context else ""
    each = f"{scoped}\n" if scoped else ""
    return (
        f"{header}\n{before}"
        f"{each}def {TARGET_PROP} : Prop := {signature_prop(target.lean_code)}\n\n"
        f"theorem {GOAL_NAME} : {TARGET_PROP} := by sorry\n"
    )


def goal_type_matches(output: str, marker: str) -> bool:
    """Whether the ``#check`` after the last ``marker`` shows the goal with the target's type."""
    _, found, tail = output.rpartition(marker + "\n")
    match = _GOAL_TYPE.search(tail) if found else None
    return match is not None and match[1].strip() == TARGET_PROP


def theorem_name(lean_code: str) -> str:
    """Name of the theorem declared by ``lean_code`` after its context, if any.

    Raises:
        ValueError: If ``lean_code`` declares no ``theorem <name>`` or its context is not allowed.
    """
    match = _NAME.match(split_context(lean_code)[1])
    if match is None:
        raise ValueError("lean_code must declare 'theorem <name>'")
    return match[1]


def theorem_parts(lean_code: str) -> tuple[str, str]:
    """Binders and conclusion of ``theorem <name> <binders> : <conclusion>``.

    Raises:
        ValueError: If ``lean_code`` is no theorem header with a top-level ``:``. A context is
            refused as well, because the parts alone would lose it.
    """
    theorem_name(lean_code)
    if split_context(lean_code)[0]:
        raise ValueError("the theorem has a context, its parts do not stand alone")
    parts = lean_code.split(None, 2)
    rest = parts[2] if len(parts) == 3 else ""
    depth = 0
    for i, char in enumerate(rest):
        if char in "([{⦃⟨":
            depth += 1
        elif char in ")]}⦄⟩":
            depth -= 1
        elif char == ":" and depth == 0 and rest[i + 1 : i + 2] != "=":
            return rest[:i].strip(), rest[i + 1 :].strip()
    raise ValueError("theorem has no top-level ':'")


def classify_axioms(theorem: str, axioms: Sequence[str], policy: AxiomPolicy) -> AxiomReport:
    rejected = tuple(a for a in axioms if a not in policy.allowed)
    sorry = tuple(a for a in rejected if a == "sorryAx")
    extra = tuple(a for a in rejected if a in EXTRA_TRUST_AXIOMS or "._native." in a)
    custom = tuple(a for a in rejected if a not in sorry and a not in extra)
    return AxiomReport(
        theorem=theorem,
        axioms=tuple(axioms),
        rejected=rejected,
        sorry=sorry,
        extra_trust=extra,
        custom=custom,
    )


def parse_axiom_report(
    output: str, marker: str, theorem: str, policy: AxiomPolicy
) -> AxiomReport | None:
    """Read the ``#print axioms`` answer after the last ``marker``; ``None`` if missing."""
    _, found, tail = output.rpartition(marker + "\n")
    if not found:
        return None
    match = _AXIOMS.search(tail)
    if match is None or match[1] != theorem:
        return None
    axioms = [a.strip() for a in (match[2] or "").split(",") if a.strip()]
    return classify_axioms(theorem, axioms, policy)


TargetLookup = Callable[[UUID], ConfirmedStatement | None]
"""Returns the confirmed target statement for a statement id, ``None`` if there is none."""


def goal_mismatches(
    request: VerifyRequest, target: ConfirmedStatement | None, toolchain: str = TOOLCHAIN
) -> tuple[str, ...]:
    """Reasons why ``request`` does not ask for exactly ``target``; empty if it does."""
    if target is None:
        return (f"no confirmed target statement for {request.statement_id}",)
    reasons = []
    if request.statement_id != target.id:
        reasons.append("statement_id differs from the confirmed target")
    if request.statement_hash != target.statement_hash:
        reasons.append("statement_hash differs from the confirmed target")
    if statement_hash(request.lean_code, target.imports, target.toolchain) != target.statement_hash:
        reasons.append("lean_code differs from the confirmed target statement")
    if target.toolchain.strip() != toolchain:
        reasons.append(f"target toolchain {target.toolchain!r} is not the checker's {toolchain!r}")
    return tuple(reasons)


def lean_source(request: VerifyRequest, imports: Sequence[str], marker: str | None = None) -> str:
    """The complete checked file: imports, statement and proof, then the axiom query."""
    header = "".join(f"import {name}\n" for name in imports)
    source = f"{header}\n{with_proof(request.lean_code, request.proof_code)}\n"
    if marker is None:
        return source
    name = theorem_name(request.lean_code)
    return f'{source}\n#eval IO.println "{marker}"\n#print axioms _root_.{name}\n'


def run_check(image: str, source: str, limits: SandboxLimits) -> SandboxResult:
    """Compile ``source`` once with ``lean`` in a fresh sandbox and return the raw run."""
    with tempfile.TemporaryDirectory(prefix="mathlab-lean-") as tmp:
        work = Path(tmp)
        (work / SOURCE_NAME).write_text(source, encoding="utf-8")
        return run_sandboxed(
            image, [LEAN_CHECK, f"{WORKDIR}/{SOURCE_NAME}"], work, limits, measure_cpu=True
        )


def run_recheck(
    image: str,
    source: str,
    statement: str,
    theorem: str,
    policy: AxiomPolicy,
    limits: SandboxLimits,
    *,
    fresh: bool = False,
) -> RecheckReport:
    """Recheck the module of ``source`` with ``leanchecker``, independent of ``run_check``.

    The module has to prove ``theorem`` as ``statement`` states it, see
    :mod:`mathlab.engines.lean_module`.
    """
    result = check_module(
        image,
        source,
        statement,
        theorem,
        policy.allowed,
        limits,
        mode="check-fresh" if fresh else "check",
        measure_cpu=True,
    )
    return RecheckReport(
        fresh=fresh,
        passed=result.passed,
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        output=(result.stdout + result.stderr)[-MAX_RECHECK_OUTPUT:],
        cpu_seconds=result.cpu_seconds,
    )


def nanoda_config(policy: AxiomPolicy) -> str:
    """nanoda configuration: export on stdin, only the policy's axioms permitted."""
    return json.dumps(
        {
            "use_stdin": True,
            "permitted_axioms": sorted(policy.allowed),
            "unpermitted_axiom_hard_error": True,
            "nat_extension": True,
            "string_extension": True,
            "print_success_message": True,
        },
        sort_keys=True,
    )


def run_independent_check(
    image: str,
    source: str,
    statement: str,
    theorem: str,
    policy: AxiomPolicy,
    limits: SandboxLimits,
) -> IndependentCheckReport:
    """Check ``theorem`` of the module of ``source`` with nanoda (F-04.13).

    As ``run_recheck``, the module has to prove ``theorem`` as ``statement`` states it.
    """
    result = check_module(
        image,
        source,
        statement,
        theorem,
        policy.allowed,
        limits,
        mode="nanoda",
        files={NANODA_CONFIG: nanoda_config(policy)},
        measure_cpu=True,
    )
    return IndependentCheckReport(
        theorem=theorem,
        passed=result.passed,
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        output=(result.stdout + result.stderr)[-MAX_RECHECK_OUTPUT:],
        cpu_seconds=result.cpu_seconds,
    )


def with_independent_check(
    response: VerifyResponse, report: IndependentCheckReport
) -> VerifyResponse:
    """``response`` with the external kernel check recorded; a failure rejects the proof."""
    if report.passed:
        note = f"independent check: {report.tool} passed"
        return response.model_copy(update={"messages": (*response.messages, note)})
    reason = "exceeded its limits" if report.timed_out else f"failed: {report.output.strip()}"
    return response.model_copy(
        update={
            "valid_steps": 0,
            "invalid_steps": response.invalid_steps + 1,
            "messages": (*response.messages, f"error: {report.tool} independent check {reason}"),
        }
    )


def with_recheck(response: VerifyResponse, recheck: RecheckReport) -> VerifyResponse:
    """``response`` with the recheck recorded; a failed recheck rejects the proof."""
    mode = "fresh " if recheck.fresh else ""
    if recheck.passed:
        note = f"recheck: {recheck.tool} {mode}passed"
        return response.model_copy(update={"messages": (*response.messages, note)})
    reason = "exceeded its limits" if recheck.timed_out else f"failed: {recheck.output.strip()}"
    return response.model_copy(
        update={
            "valid_steps": 0,
            "invalid_steps": response.invalid_steps + 1,
            "messages": (*response.messages, f"error: {recheck.tool} {mode}recheck {reason}"),
        }
    )


class StatementElaborator:
    """Elaborates a statement without proof in a fresh sandbox per call (F-22.10).

    It answers whether Lean accepts the statement as one, never whether it is true or means what
    was asked. ``mathlab.problems.autoformalization`` asks it before anyone reads a candidate.
    Unlike the REPL (F-04.02) no process lives between two calls.
    """

    def __init__(self, image: str = IMAGE, limits: SandboxLimits | None = None) -> None:
        self._image = image
        self._limits = limits or DEFAULT_LIMITS

    async def open_goal(self, statement: str, ctx: RequestContext) -> None:
        """Return if ``statement := by sorry`` elaborates with Mathlib imported.

        Raises:
            EngineFailureError: ``SYNTAX_ERROR`` with Lean's message if it does not elaborate.
            EngineTimeoutError: If Lean exceeded its limits.
            EngineUnavailableError: If the sandbox cannot be started.
        """
        await call_engine(asyncio.to_thread(self._run, statement, ctx), ctx)

    def _run(self, statement: str, ctx: RequestContext) -> None:
        limits = self._limits.model_copy(update={"timeout_seconds": ctx.timeout_seconds})
        try:
            result = run_check(
                self._image, f"import Mathlib\n\n{with_proof(statement, 'by sorry')}\n", limits
            )
        except FileNotFoundError as error:
            raise EngineUnavailableError(
                f"sandbox unavailable: {error}", trace_id=ctx.trace_id
            ) from error
        if result.failure_class is FailureClass.RESOURCE_EXHAUSTION:
            raise EngineTimeoutError("lean exceeded its sandbox limits", trace_id=ctx.trace_id)
        found = _diagnostics(result.stdout + result.stderr)
        errors = [text for severity, text in found if severity == "error"]
        if not errors and result.exit_code != 0:
            # Lean said nothing about the statement, so the sandbox failed, not the candidate.
            raise EngineUnavailableError(
                f"lean exited with {result.exit_code}: {result.stderr[-500:]}".strip(),
                trace_id=ctx.trace_id,
            )
        sorries = sum(severity == "warning" and bool(_SORRY.search(t)) for severity, t in found)
        if not errors and sorries != 1:
            errors = ["the text is not exactly one theorem statement"]
        if errors:
            raise EngineFailureError(
                "\n".join(errors), FailureCode.SYNTAX_ERROR, trace_id=ctx.trace_id
            )


def _diagnostics(output: str) -> list[tuple[str, str]]:
    """Split Lean output into ``(severity, text)`` per diagnostic."""
    starts = list(_DIAGNOSTIC.finditer(output))
    return [
        (m[1], output[m.end() : nxt.start() if nxt else len(output)].strip())
        for m, nxt in zip(starts, [*starts[1:], None], strict=False)
    ]


def response_from(
    result: SandboxResult,
    info: EngineInfo,
    axioms: AxiomReport | None = None,
    *,
    require_axioms: bool = False,
) -> VerifyResponse:
    """Map a finished sandbox run and its axiom report to the contract response.

    With ``require_axioms`` a missing report is an error; ``LeanChecker`` always sets it.
    """
    diagnostics = _diagnostics(result.stdout + result.stderr)
    lean_errors = [text for severity, text in diagnostics if severity == "error"]
    extra: list[str] = []
    if result.exit_code != 0 and not lean_errors:
        extra.append(f"lean exited with {result.exit_code}: {result.stderr[-500:]}".strip())
    if axioms is not None and axioms.rejected:
        extra.append(f"rejected axioms: {', '.join(axioms.rejected)}")
    if axioms is None and require_axioms:
        extra.append("axiom report missing")
    errors = lean_errors + extra
    sorries = sum(
        severity == "warning" and _SORRY.search(text) is not None for severity, text in diagnostics
    )
    unresolved = sorries + sum("unsolved goals" in text for text in lean_errors)
    summary = () if axioms is None else (f"axioms: {', '.join(axioms.axioms) or 'none'}",)
    return VerifyResponse(
        checker=info.name,
        checker_version=info.version,
        valid_steps=0 if errors or unresolved else 1,
        invalid_steps=len(errors),
        unresolved_goals=unresolved,
        cpu_seconds=result.cpu_seconds,
        messages=(
            *(f"{severity}: {text}" for severity, text in diagnostics),
            *(f"error: {text}" for text in extra),
            *summary,
        ),
    )


class LeanChecker:
    """Trusted ``VerificationEngine``: one sandboxed ``lean`` run per proof."""

    def __init__(
        self,
        image: str = IMAGE,
        limits: SandboxLimits | None = None,
        policy: AxiomPolicy | None = None,
        targets: TargetLookup | None = None,
        *,
        fresh_recheck: bool = False,
        forms: FormLookup | None = None,
        protection: ProtectionLevel = ProtectionLevel.STANDARD,
    ) -> None:
        self._forms = forms
        self._protection = protection
        self._image = image
        self._limits = limits or DEFAULT_LIMITS
        self._targets = targets
        self._policy = policy or AxiomPolicy()
        self._fresh_recheck = fresh_recheck
        self._info = EngineInfo(name="lean", version=LEAN_VERSION)

    @property
    def info(self) -> EngineInfo:
        return self._info

    @property
    def policy(self) -> AxiomPolicy:
        return self._policy

    @property
    def fresh_recheck(self) -> bool:
        return self._fresh_recheck

    @property
    def protection(self) -> ProtectionLevel:
        return self._protection

    def _second_checks(
        self,
        response: VerifyResponse,
        source: str,
        limits: SandboxLimits,
        target: ConfirmedStatement,
        theorem: str,
        ctx: RequestContext,
    ) -> tuple[VerifyResponse, RecheckReport | None, IndependentCheckReport | None]:
        """Recheck and, with protection ``HIGH``, the independent kernel; each only if passed."""
        recheck = independent = None
        statement = statement_source(target, theorem)
        try:
            if response.valid_steps > 0:
                recheck = run_recheck(
                    self._image,
                    source,
                    statement,
                    theorem,
                    self._policy,
                    limits,
                    fresh=self._fresh_recheck,
                )
                response = with_recheck(response, recheck)
            if response.valid_steps > 0 and self._protection is ProtectionLevel.HIGH:
                independent = run_independent_check(
                    self._image, source, statement, theorem, self._policy, limits
                )
                response = with_independent_check(response, independent)
        except FileNotFoundError as error:
            raise EngineUnavailableError(
                f"sandbox unavailable: {error}", trace_id=ctx.trace_id
            ) from error
        runs = [response.cpu_seconds, *(r.cpu_seconds for r in (recheck, independent) if r)]
        total = None if None in runs else sum(c for c in runs if c is not None)
        return response.model_copy(update={"cpu_seconds": total}), recheck, independent

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        response, _ = await self.check(request, ctx)
        return response

    async def check(
        self, request: VerifyRequest, ctx: RequestContext
    ) -> tuple[VerifyResponse, AxiomReport | None]:
        """Like ``verify``, plus the axiom report."""
        outcome = await self.check_outcome(request, ctx)
        return outcome.response, outcome.axioms

    async def check_outcome(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        """Like ``verify``, plus source, raw output and settings for the archive (F-04.07).

        Each call is the span ``lean.check`` with duration, result and the bound
        ``proof_node_id`` (F-23.02).
        """
        with span(
            "lean.check",
            **{"lean.version": self._info.version, "statement_id": str(request.statement_id)},
        ) as current:
            outcome = await call_engine(asyncio.to_thread(self._run, request, ctx), ctx)
            response = outcome.response
            passed = (
                response.valid_steps > 0
                and response.invalid_steps == 0
                and response.unresolved_goals == 0
            )
            current.set_attribute("lean.result", "passed" if passed else "failed")
            current.set_attribute("lean.invalid_steps", response.invalid_steps)
            current.set_attribute("lean.unresolved_goals", response.unresolved_goals)
            return outcome

    def matches_target(self, request: VerifyRequest) -> bool:
        """Whether ``request`` asks for a target, or an archived form of it, this checker knows.

        ``check_outcome`` refuses every other request. The verification cache asks before it
        serves a stored result, so a hit passes the same goal match as a Lean run (F-04.18).
        """
        target = None if self._targets is None else self._targets(request.statement_id)
        mismatches = goal_mismatches(request, target)
        return not mismatches or self._form_for(request, target, mismatches) is not None

    def _run(self, request: VerifyRequest, ctx: RequestContext) -> CheckOutcome:
        target = None if self._targets is None else self._targets(request.statement_id)
        mismatches = goal_mismatches(request, target)
        form = self._form_for(request, target, mismatches)
        if form is not None and target is not None:
            return self._run_form(request, ctx, target, form)
        if target is None or mismatches:
            raise EngineFailureError(
                "goal mismatch: " + "; ".join(mismatches),
                FailureCode.SEMANTIC_MISMATCH,
                trace_id=ctx.trace_id,
            )
        # Compile the confirmed statement itself, not the request's copy of it.
        trusted = request.model_copy(update={"lean_code": target.lean_code})
        try:
            name = theorem_name(trusted.lean_code)
        except ValueError as error:
            raise EngineFailureError(
                str(error), FailureCode.SYNTAX_ERROR, trace_id=ctx.trace_id
            ) from error
        limits = self._limits.model_copy(update={"timeout_seconds": ctx.timeout_seconds})
        marker = f"MATHLAB-AXIOMS-{uuid4().hex}"
        source = lean_source(trusted, target.imports, marker)
        try:
            result = run_check(self._image, source, limits)
        except FileNotFoundError as error:
            raise EngineUnavailableError(
                f"sandbox unavailable: {error}", trace_id=ctx.trace_id
            ) from error
        if result.failure_class is FailureClass.RESOURCE_EXHAUSTION:
            raise EngineTimeoutError("lean exceeded its sandbox limits", trace_id=ctx.trace_id)
        report = parse_axiom_report(result.stdout, marker, name, self._policy)
        response = response_from(result, self._info, report, require_axioms=True)
        response, recheck, independent = self._second_checks(
            response, source, limits, target, name, ctx
        )
        return CheckOutcome(
            target=target,
            request=trusted,
            image=self._image,
            limits=limits,
            policy=self._policy,
            marker=marker,
            source=source,
            result=result,
            response=response,
            axioms=report,
            recheck=recheck,
            independent=independent,
        )

    def _form_for(
        self,
        request: VerifyRequest,
        target: ConfirmedStatement | None,
        mismatches: tuple[str, ...],
    ) -> EquivalentForm | None:
        """The archived form the request proves, if its statement is the only mismatch."""
        if target is None or self._forms is None:
            return None
        if mismatches != ("lean_code differs from the confirmed target statement",):
            return None
        form_hash = statement_hash(request.lean_code, target.imports, target.toolchain)
        form = self._forms(target.id, form_hash)
        if form is None or (form.target_id, form.target_hash, form.form_hash) != (
            target.id,
            target.statement_hash,
            form_hash,
        ):
            return None
        return form

    def _run_form(
        self,
        request: VerifyRequest,
        ctx: RequestContext,
        target: ConfirmedStatement,
        form: EquivalentForm,
    ) -> CheckOutcome:
        trusted = request.model_copy(update={"lean_code": form.lean_code})
        try:
            source = equivalence_source(
                target, form, request.proof_code, marker := f"MATHLAB-AXIOMS-{uuid4().hex}"
            )
        except ValueError as error:
            raise EngineFailureError(
                str(error), FailureCode.SYNTAX_ERROR, trace_id=ctx.trace_id
            ) from error
        limits = self._limits.model_copy(update={"timeout_seconds": ctx.timeout_seconds})
        try:
            result = run_check(self._image, source, limits)
        except FileNotFoundError as error:
            raise EngineUnavailableError(
                f"sandbox unavailable: {error}", trace_id=ctx.trace_id
            ) from error
        if result.failure_class is FailureClass.RESOURCE_EXHAUSTION:
            raise EngineTimeoutError("lean exceeded its sandbox limits", trace_id=ctx.trace_id)
        report = parse_axiom_report(result.stdout, marker, GOAL_NAME, self._policy)
        response = response_from(result, self._info, report, require_axioms=True)
        if response.valid_steps > 0 and not goal_type_matches(result.stdout, marker):
            response = response.model_copy(
                update={
                    "valid_steps": 0,
                    "invalid_steps": response.invalid_steps + 1,
                    "messages": (*response.messages, "error: goal type differs from the target"),
                }
            )
        response, recheck, independent = self._second_checks(
            response, source, limits, target, GOAL_NAME, ctx
        )
        if response.valid_steps > 0:
            response = response.model_copy(
                update={"messages": (*response.messages, f"equivalence: {form.id}")}
            )
        return CheckOutcome(
            target=target,
            request=trusted,
            image=self._image,
            limits=limits,
            policy=self._policy,
            marker=marker,
            source=source,
            result=result,
            response=response,
            axioms=report,
            recheck=recheck,
            independent=independent,
            equivalence=form,
        )


__all__ = [
    "DEFAULT_LIMITS",
    "EXTRA_TRUST_AXIOMS",
    "IMAGE",
    "INDEPENDENT_TOOL",
    "LEAN_CHECK",
    "LEAN_VERSION",
    "MAX_RECHECK_OUTPUT",
    "STANDARD_AXIOMS",
    "TOOLCHAIN",
    "AxiomPolicy",
    "AxiomReport",
    "CheckOutcome",
    "EquivalentForm",
    "FormLookup",
    "IndependentCheckReport",
    "LeanChecker",
    "ProtectionLevel",
    "RecheckReport",
    "StatementElaborator",
    "TargetLookup",
    "classify_axioms",
    "equivalence_source",
    "equivalent_form",
    "goal_mismatches",
    "goal_type_matches",
    "lean_source",
    "nanoda_config",
    "parse_axiom_report",
    "response_from",
    "run_check",
    "run_independent_check",
    "run_recheck",
    "theorem_name",
    "with_independent_check",
    "with_recheck",
]
