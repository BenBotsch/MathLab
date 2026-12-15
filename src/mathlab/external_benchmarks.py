"""Import of the external benchmarks miniF2F, ProofNet and PutnamBench (ARCH §16.1; F-11.06).

``benchmarks/<name>/v<version>/tasks.json`` holds the Lean statements of one pinned upstream
commit. Each task records its statement hash (F-01.03) and whether the statement compiles with
the pinned toolchain; an incompatible task keeps the Lean error as reason. A released version is
never changed, a new upstream commit or toolchain is a new version.

The importer takes formal statements only:

* Natural language texts are excerpts of textbooks and contest collections, whose rights the
  upstream licence may not cover. They are not copied; ``natural_statement_hash`` identifies the
  text at the pinned commit.
* Proofs, helper lemmas and comments are dropped, so no solution reaches an agent.
* PutnamBench names the answer in a comment. It goes to ``benchmarks/<name>/answers/``, outside
  the version directory, like the holdout references of the golden list (F-11.01).

``answer_form`` says whether the answer of a task is part of its statement, which F-11.07 needs.

Import: ``python -m mathlab.external_benchmarks import minif2f --source <checkout> --image <image>``
Recheck: ``python -m mathlab.external_benchmarks check minif2f --image <image>``
"""

import argparse
import asyncio
import hashlib
import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.contracts import EngineTimeoutError, RequestContext, VerifyRequest
from mathlab.core.target import HASH_PREFIX, statement_hash
from mathlab.engines.lean_check import TOOLCHAIN, theorem_name
from mathlab.engines.lean_repl import LeanReplEngine

REPO_ROOT = Path(__file__).resolve().parents[2]
BENCHMARKS = REPO_ROOT / "benchmarks"
VERSION = 1
CHECK_TIMEOUT_SECONDS = 300.0
"""Also covers loading Mathlib, the slowest single step."""
_REASON_LIMIT = 400
_SHA = r"^sha256:[0-9a-f]{64}$"
_BLOCK_COMMENT = re.compile(r"/-.*?-/", re.DOTALL)
_LINE_COMMENT = re.compile(r"[ \t]*--[^\n]*")
_DOCSTRING = re.compile(r"/--(.*?)-/", re.DOTALL)
_THEOREM_LINE = re.compile(r"^theorem\s", re.MULTILINE)
_SORRY_END = re.compile(r":=\s*(?:by\s+)?sorry\s*$")
_LEMMA = re.compile(r"^(?:private\s+|protected\s+)?(?:lemma|theorem)\s", re.MULTILINE)
_SEALED = re.compile(
    r"^(?:noncomputable )?abbrev \S+_solution\b(?:(?!:=\s*sorry)[\s\S])*:=\s*sorry[ \t]*\n"
    r"((?:--[^\n]*\n)+)",
    re.MULTILINE,
)


class BenchmarkImportError(ValueError):
    """Raised if upstream files are not the pinned ones or cannot be parsed."""


class AnswerForm(StrEnum):
    """Where the answer of a task stands, as far as upstream marks it."""

    UNMARKED = "UNMARKED"
    """Upstream marks no answer; the task may still state one."""
    IN_STATEMENT = "IN_STATEMENT"
    """The statement contains the answer (``answer(...)`` in miniF2F)."""
    SEALED = "SEALED"
    """The statement refers to an answer left open with ``sorry`` (PutnamBench)."""


class Compatibility(StrEnum):
    COMPATIBLE = "COMPATIBLE"
    INCOMPATIBLE = "INCOMPATIBLE"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ExternalTask(_Model):
    id: str = Field(min_length=1)
    """Name of the theorem, unique within the benchmark."""
    subset: str = Field(min_length=1)
    """Upstream split (miniF2F), textbook (ProofNet) or competition year (PutnamBench)."""
    context: str = ""
    """``open`` lines, options and definitions that precede the statement."""
    lean_statement: str = Field(min_length=1)
    statement_hash: str = Field(pattern=_SHA)
    """Hash of F-01.03 over context and statement."""
    natural_statement_hash: str | None = Field(default=None, pattern=_SHA)
    answer_form: AnswerForm = AnswerForm.UNMARKED
    compatibility: Compatibility
    incompatibility_reason: str | None = None
    auto_implicit: bool = False
    """Compiles only because Lean binds an undeclared name as a variable (``autoImplicit``)."""

    @property
    def source(self) -> str:
        return join_source(self.context, self.lean_statement)

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if theorem_name(self.lean_statement) != self.id:
            raise ValueError(f"{self.id}: lean_statement must declare the theorem of that name")
        if _SORRY_END.search(self.lean_statement) or "sorry" in self.lean_statement:
            raise ValueError(f"{self.id}: lean_statement must not contain a proof")
        if _LEMMA.search(self.context):
            raise ValueError(f"{self.id}: context must not contain lemmas")
        if ("sorry" in self.context) != (self.answer_form is AnswerForm.SEALED):
            raise ValueError(f"{self.id}: exactly sealed tasks leave a definition open")
        if (self.compatibility is Compatibility.INCOMPATIBLE) != bool(self.incompatibility_reason):
            raise ValueError(f"{self.id}: exactly incompatible tasks need a reason")
        if self.auto_implicit and self.compatibility is Compatibility.INCOMPATIBLE:
            raise ValueError(f"{self.id}: only compatible tasks rely on auto-bound names")
        return self


class Upstream(_Model):
    """The pinned origin of a benchmark."""

    repository: str
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    license: str = Field(min_length=1)
    toolchain: str
    """Toolchain upstream compiles with."""
    files_digest: str = Field(pattern=_SHA)
    """``files_digest`` over the files the import reads."""


class ExternalBenchmark(_Model):
    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    upstream: Upstream
    toolchain: str
    """Toolchain the compatibility was checked with."""
    imports: tuple[str, ...]
    tasks: tuple[ExternalTask, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if len({t.id for t in self.tasks}) != len(self.tasks):
            raise ValueError("duplicate task id")
        for task in self.tasks:
            if task.statement_hash != statement_hash(task.source, self.imports, self.toolchain):
                raise ValueError(f"{task.id}: statement_hash does not match its statement")
        return self

    def compatible(self) -> tuple[ExternalTask, ...]:
        return tuple(t for t in self.tasks if t.compatibility is Compatibility.COMPATIBLE)


class CheckResult(_Model):
    """Outcome of elaborating one statement; ``reason`` is ``None`` if it compiles."""

    reason: str | None = None
    auto_implicit: bool = False


class ParsedTask(_Model):
    """An upstream task before the compatibility check."""

    id: str
    subset: str
    context: str
    lean_statement: str
    natural_statement: str | None
    answer_form: AnswerForm = AnswerForm.UNMARKED
    answers: tuple[str, ...] = ()
    """Sealed answers in the order of the open definitions."""


class Source(_Model):
    """What to read from an upstream checkout and how."""

    upstream: Upstream
    patterns: tuple[str, ...]
    parse: Callable[[Mapping[str, str]], list[ParsedTask]]


def join_source(context: str, statement: str) -> str:
    return f"{context}\n\n{statement}" if context else statement


def _hash(text: str) -> str:
    return HASH_PREFIX + hashlib.sha256(text.encode("utf-8")).hexdigest()


def files_digest(files: Mapping[str, str]) -> str:
    """One hash over names and contents, independent of the reading order."""
    return _hash("".join(f"{name}\0{_hash(files[name])}\n" for name in sorted(files)))


def _strip_comments(text: str) -> str:
    text = _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _statement(text: str) -> str:
    """The theorem header without comments and without its proof."""
    code = _strip_comments(text)
    end = _SORRY_END.search(code)
    if end is not None:
        return code[: end.start()].rstrip()
    depth = 0
    for i, char in enumerate(code):
        depth += (char in "([{⦃⟨") - (char in ")]}⦄⟩")
        if depth == 0 and code.startswith(":=", i):
            return code[:i].rstrip()
    raise BenchmarkImportError(f"no proof separator in: {code[:80]}")


def _natural(text: str) -> str | None:
    found = _DOCSTRING.findall(text)
    return found[-1].strip() if found else None


def _inline_answers(statement: str) -> tuple[str, bool]:
    """Replace the marker ``answer(t)`` by ``(t)``; it needs a package outside Mathlib."""
    plain = re.sub(r"\banswer\(", "(", statement)
    return plain, plain != statement


def parse_minif2f(files: Mapping[str, str]) -> list[ParsedTask]:
    """``MiniF2F/Valid.lean`` and ``MiniF2F/Test.lean``: many theorems below shared ``open``s."""
    tasks = []
    for path, text in sorted(files.items()):
        head, *blocks = _THEOREM_LINE.split(text)
        shared = "\n".join(line for line in head.splitlines() if line.startswith("open "))
        before = head
        for block in blocks:
            # Everything after the proof of this theorem belongs to the next one.
            cut = re.search(r"\n(?=/-|--|open |\Z)", block)
            body, after = (block[: cut.start()], block[cut.start() :]) if cut else (block, "")
            statement, marked = _inline_answers(_statement("theorem " + body))
            own = [x for x in before.splitlines() if x.startswith("open ") and x.endswith(" in")]
            tasks.append(
                ParsedTask(
                    id=theorem_name(statement),
                    subset=Path(path).stem.lower(),
                    context="\n".join([shared, *own]),
                    lean_statement=statement,
                    natural_statement=_natural(before),
                    answer_form=AnswerForm.IN_STATEMENT if marked else AnswerForm.UNMARKED,
                )
            )
            before = after
    return tasks


def _context(*parts: str) -> str:
    """Join context parts without imports and comments."""
    code = _strip_comments("\n\n".join(parts))
    lines = [line for line in code.splitlines() if not line.startswith("import ")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse_proofnet(files: Mapping[str, str]) -> list[ParsedTask]:
    """One JSON object per line with header, helper definitions and statement."""
    tasks = []
    for text in files.values():
        for line in text.splitlines():
            row = json.loads(line)
            start = _THEOREM_LINE.search(row["formal_stmt"])
            if start is None:
                raise BenchmarkImportError(f"{row['name']}: no theorem")
            # Helper lemmas are parts of a proof. Definitions come before them.
            helper = _strip_comments(row["helper"])
            lemma = _LEMMA.search(helper)
            options = row["formal_stmt"][: start.start()]
            tasks.append(
                ParsedTask(
                    id=row["name"],
                    subset=row["textbook"],
                    context=_context(
                        row["header"], helper[: lemma.start()] if lemma else helper, options
                    ),
                    lean_statement=_statement(row["formal_stmt"][start.start() :]),
                    natural_statement=row["informal_stmt"].strip(),
                )
            )
    return tasks


def parse_putnambench(files: Mapping[str, str]) -> list[ParsedTask]:
    """One file per problem; ``abbrev ..._solution := sorry`` is followed by the answer."""
    tasks = []
    for path, text in sorted(files.items()):
        start = _THEOREM_LINE.search(text)
        if start is None:
            raise BenchmarkImportError(f"{path}: no theorem")
        head = text[: start.start()]
        answers = tuple(
            "\n".join(line.removeprefix("--").strip() for line in m[1].splitlines())
            for m in _SEALED.finditer(head)
        )
        context = _context(head)
        if context.count("sorry") != len(answers):
            raise BenchmarkImportError(f"{path}: {len(answers)} answers for its open definitions")
        statement = _statement(text[start.start() :])
        tasks.append(
            ParsedTask(
                id=theorem_name(statement),
                subset=Path(path).stem.split("_")[1],
                context=context,
                lean_statement=statement,
                natural_statement=_natural(head),
                answer_form=AnswerForm.SEALED if answers else AnswerForm.UNMARKED,
                answers=answers,
            )
        )
    return tasks


SOURCES: dict[str, Source] = {
    "minif2f": Source(
        upstream=Upstream(
            repository="https://github.com/google-deepmind/miniF2F",
            commit="f0a20e14c1eeccd859d51bb4c2b3ee487889c303",
            license="Apache-2.0",
            toolchain="leanprover/lean4:v4.27.0",
            files_digest="sha256:cfc702e4beb8955d61da3855c0e5f949fed1edd8b68190330efab6c0a637ad2c",
        ),
        patterns=("MiniF2F/Test.lean", "MiniF2F/Valid.lean"),
        parse=parse_minif2f,
    ),
    "proofnet": Source(
        upstream=Upstream(
            repository="https://github.com/marcusm117/ProofNet-Verified",
            commit="57c4e00534b242138713909050dcaf2162e34c4b",
            license="Apache-2.0",
            toolchain="leanprover/lean4:v4.34.0",
            files_digest="sha256:c1298ebef74bb043dc90df52a793223bcd6448a649cae357bcb8fc25de7de43c",
        ),
        patterns=("data/proofnet-verified-latest.jsonl",),
        parse=parse_proofnet,
    ),
    "putnambench": Source(
        upstream=Upstream(
            repository="https://github.com/trishullab/PutnamBench",
            commit="5fb50bbcdc24954889e571005dee91c199384360",
            license="Apache-2.0",
            toolchain="leanprover/lean4:v4.33.1",
            files_digest="sha256:aa060b1940598f71d3c6487e6207e0fe5576655945e551faf4c7088f92b0673a",
        ),
        patterns=("lean4/src/*.lean",),
        parse=parse_putnambench,
    ),
}
"""The upstream commits this repository imports. ProofNet itself is Lean 3 only."""


def read_source(name: str, checkout: Path) -> list[ParsedTask]:
    """Parse a benchmark from an upstream checkout.

    Raises:
        BenchmarkImportError: If the files are not those of the pinned commit.
    """
    source = SOURCES[name]
    files = {
        path.relative_to(checkout).as_posix(): path.read_bytes().decode("utf-8")
        for pattern in source.patterns
        for path in sorted(checkout.glob(pattern))
    }
    digest = files_digest(files)
    if digest != source.upstream.files_digest:
        raise BenchmarkImportError(
            f"{name}: {len(files)} file(s) with digest {digest} do not match commit "
            f"{source.upstream.commit}"
        )
    return source.parse(files)


def tasks_path(name: str, version: int = VERSION, root: Path = BENCHMARKS) -> Path:
    return root / name / f"v{version}" / "tasks.json"


def answers_path(name: str, version: int = VERSION, root: Path = BENCHMARKS) -> Path:
    """Sealed answers; agents must not read them."""
    return root / name / "answers" / f"v{version}.json"


def load_external(name: str, version: int = VERSION, root: Path = BENCHMARKS) -> ExternalBenchmark:
    """Load and validate one imported benchmark version."""
    return ExternalBenchmark.model_validate_json(tasks_path(name, version, root).read_bytes())


def load_answers(
    name: str, version: int = VERSION, root: Path = BENCHMARKS
) -> dict[str, tuple[str, ...]]:
    """Sealed answers by task id; for evaluation only, never for an agent context."""
    raw = json.loads(answers_path(name, version, root).read_text(encoding="utf-8"))
    return {task: tuple(answers) for task, answers in raw.items()}


async def check_sources(
    sources: Iterable[tuple[str, str]],
    engine_factory: Callable[[], LeanReplEngine],
    timeout_seconds: float = CHECK_TIMEOUT_SECONDS,
) -> dict[str, CheckResult]:
    """Elaborate every ``(id, source)`` with ``sorry``.

    The first try turns ``autoImplicit`` off, so a name Mathlib no longer has cannot silently
    become a variable. A statement that compiles only with Lean's default is compatible and
    marked. One that exceeds the time limit is incompatible; the REPL is then replaced.
    """
    results: dict[str, CheckResult] = {}
    engine: LeanReplEngine | None = None

    def ctx() -> RequestContext:
        return RequestContext(uuid4(), uuid4().hex, timeout_seconds)

    async def failure(engine: LeanReplEngine, source: str, prefix: str) -> str | None:
        request = VerifyRequest(
            statement_id=uuid4(),
            statement_hash=_hash(source),
            lean_code=prefix + source,
            proof_code="by sorry",
        )
        response = await engine.verify(request, ctx())
        errors = [m for m in response.messages if m.startswith("error: ")]
        if errors:
            return errors[0].removeprefix("error: ").strip()[:_REASON_LIMIT]
        expected = 1 + source.count("sorry")
        if response.unresolved_goals != expected:
            return f"{response.unresolved_goals} open goals instead of {expected}"
        return None

    try:
        for task, source in sources:
            if engine is None:
                engine = engine_factory()
                await engine.start(ctx())
            try:
                strict = await failure(engine, source, "set_option autoImplicit false\n\n")
                reason = await failure(engine, source, "") if strict else None
            except EngineTimeoutError:
                engine.close()
                engine = None
                results[task] = CheckResult(reason=f"no result within {timeout_seconds:g} s")
                continue
            results[task] = CheckResult(
                reason=reason, auto_implicit=strict is not None and reason is None
            )
    finally:
        if engine is not None:
            engine.close()
    return results


def build(
    name: str, parsed: Sequence[ParsedTask], results: Mapping[str, CheckResult]
) -> ExternalBenchmark:
    """Combine parsed tasks and compatibility results into a benchmark version."""
    imports = ("Mathlib",)
    return ExternalBenchmark(
        name=name,
        version=VERSION,
        upstream=SOURCES[name].upstream,
        toolchain=TOOLCHAIN,
        imports=imports,
        tasks=tuple(
            ExternalTask(
                id=p.id,
                subset=p.subset,
                context=p.context,
                lean_statement=p.lean_statement,
                statement_hash=statement_hash(
                    join_source(p.context, p.lean_statement), imports, TOOLCHAIN
                ),
                natural_statement_hash=_hash(p.natural_statement) if p.natural_statement else None,
                answer_form=p.answer_form,
                compatibility=Compatibility.INCOMPATIBLE
                if results[p.id].reason
                else Compatibility.COMPATIBLE,
                incompatibility_reason=results[p.id].reason,
                auto_implicit=results[p.id].auto_implicit,
            )
            for p in parsed
        ),
    )


def write(benchmark: ExternalBenchmark, parsed: Sequence[ParsedTask], root: Path) -> None:
    """Write a new version.

    Raises:
        FileExistsError: If the version exists; versions are never changed.
    """
    answers = {p.id: list(p.answers) for p in parsed if p.answers}
    files = {
        tasks_path(benchmark.name, benchmark.version, root): benchmark.model_dump(
            mode="json", exclude_none=True
        )
    }
    if answers:
        files[answers_path(benchmark.name, benchmark.version, root)] = answers
    for path in files:
        if path.exists():
            raise FileExistsError(f"{path} exists; an imported version is never changed")
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")


def _import(name: str, checkout: Path, image: str, root: Path) -> int:
    parsed = read_source(name, checkout)
    sources = [(p.id, join_source(p.context, p.lean_statement)) for p in parsed]
    results = asyncio.run(check_sources(sources, lambda: LeanReplEngine(image=image)))
    benchmark = build(name, parsed, results)
    write(benchmark, parsed, root)
    print(f"{name}: {len(benchmark.tasks)} tasks, {len(benchmark.compatible())} compatible")
    return 0


def _check(name: str, image: str, root: Path) -> int:
    benchmark = load_external(name, root=root)
    sources = [(t.id, t.source) for t in benchmark.tasks]
    results = asyncio.run(check_sources(sources, lambda: LeanReplEngine(image=image)))
    changed = [
        t.id
        for t in benchmark.tasks
        if (results[t.id].reason is None, results[t.id].auto_implicit)
        != (t.compatibility is Compatibility.COMPATIBLE, t.auto_implicit)
    ]
    for task in changed:
        print(f"CHANGED: {task}: {results[task].reason or 'compiles'}", file=sys.stderr)
    print(f"{name}: {len(sources)} tasks checked, {len(changed)} differ from the record")
    return 1 if changed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("import", "check"):
        sub = commands.add_parser(command)
        sub.add_argument("name", choices=sorted(SOURCES))
        sub.add_argument("--image", required=True, help="Lean image, e.g. mathlab-lean:latest")
        sub.add_argument("--root", type=Path, default=BENCHMARKS)
        if command == "import":
            sub.add_argument("--source", type=Path, required=True, help="upstream checkout")
    args = parser.parse_args(argv)
    if args.command == "import":
        return _import(args.name, args.source, args.image, args.root)
    return _check(args.name, args.image, args.root)


__all__ = [
    "SOURCES",
    "AnswerForm",
    "BenchmarkImportError",
    "CheckResult",
    "Compatibility",
    "ExternalBenchmark",
    "ExternalTask",
    "ParsedTask",
    "Source",
    "Upstream",
    "answers_path",
    "build",
    "check_sources",
    "files_digest",
    "load_answers",
    "load_external",
    "main",
    "parse_minif2f",
    "parse_proofnet",
    "parse_putnambench",
    "read_source",
    "tasks_path",
    "write",
]

if __name__ == "__main__":
    raise SystemExit(main())
